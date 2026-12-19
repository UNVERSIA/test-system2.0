from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Any

import pandas as pd

from .archive import artifact_hashes
from .mapping import NormalizationResult, missing_fields, normalize_records, suggest_mappings
from .provenance import (
    ROOT, DATA_ROOT, MAX_UPLOAD_BYTES, PROCESSED, QUARANTINE, RUNTIME_MAPPINGS,
    atomic_json, incoming_dir, load_manifest, new_manifest, processed_dir,
    quarantine_dir, safe_filename, save_manifest, sha256_file, source_path,
)
from .quality import audit_quality, report_html, report_markdown
from .readers import preview_rows, read_frame, sheet_names, validate_file_type
from .schemas import (
    ColumnMapping, DetectRequest, DetectResponse, ImportManifest, MappingRequest,
    MappingResponse, PreviewRequest, QualityReport, SheetPreview, StandardizeResponse,
)


class IngestionService:
    def upload(self, filename: str, stream: BinaryIO) -> ImportManifest:
        safe = safe_filename(filename)
        suffix = Path(safe).suffix.lower()
        if suffix not in {".csv", ".xlsx"}:
            raise ValueError("文件类型不在白名单内，仅支持 .csv 和 .xlsx")
        # The ID is generated before writing so raw and derived files never share
        # a user-controlled directory. Content is never written to normal logs.
        import uuid
        import_id = uuid.uuid4().hex
        target_dir = incoming_dir(import_id)
        target_dir.mkdir(parents=True, exist_ok=False)
        target = target_dir / f"source{suffix}"
        size = 0
        try:
            with target.open("wb") as output:
                while block := stream.read(1024 * 1024):
                    size += len(block)
                    if size > MAX_UPLOAD_BYTES:
                        raise ValueError("上传文件超过25 MiB限制")
                    output.write(block)
            if size == 0:
                raise ValueError("空文件不允许导入")
            validate_file_type(target)
            digest = sha256_file(target)
            sheets = sheet_names(target)
            demo_hashes = {sha256_file(path) for path in (ROOT / "data" / "demo").glob("*") if path.suffix.lower() in {".csv", ".xlsx"}}
            classification = "DEIDENTIFIED_DEMO" if digest in demo_hashes else "UNVERIFIED_UPLOAD"
            manifest = ImportManifest(
                import_id=import_id, original_filename=safe, stored_filename=target.name,
                sha256=digest, size_bytes=size, imported_at=pd.Timestamp.now(tz="UTC").to_pydatetime(),
                sheets=sheets, source_classification=classification,
            )
            save_manifest(manifest)
            return manifest
        except Exception:
            shutil.rmtree(target_dir, ignore_errors=True)
            shutil.rmtree(processed_dir(import_id), ignore_errors=True)
            raise

    def sheets(self, import_id: str) -> list[str]:
        return sheet_names(source_path(load_manifest(import_id)))

    def _frame(self, manifest: ImportManifest, sheet_name: str | None = None, header_rows: int | None = None):
        return read_frame(source_path(manifest), sheet_name or manifest.selected_sheet, header_rows or manifest.header_rows)

    def preview(self, request: PreviewRequest) -> SheetPreview:
        manifest = load_manifest(request.import_id)
        frame, selected, sheets = self._frame(manifest, request.sheet_name, request.header_rows)
        manifest.selected_sheet = selected
        manifest.header_rows = request.header_rows
        save_manifest(manifest)
        return SheetPreview(import_id=request.import_id, sheet_name=selected, columns=list(frame.columns), rows=preview_rows(frame, request.rows), total_rows=len(frame), sheets=sheets, header_rows=request.header_rows)

    def detect(self, request: DetectRequest) -> DetectResponse:
        manifest = load_manifest(request.import_id)
        frame, selected, _ = self._frame(manifest, request.sheet_name, request.header_rows)
        mappings, timestamp, layout = suggest_mappings(frame.columns)
        manifest.selected_sheet = selected
        manifest.header_rows = request.header_rows
        save_manifest(manifest)
        present = {item.standard_tag for item in mappings if item.standard_tag and not item.standard_tag.startswith("__")}
        if any(item.standard_tag == "__quality__" for item in mappings):
            present.add("quality_code")
        return DetectResponse(import_id=request.import_id, sheet_name=selected, layout=layout, timestamp_column=timestamp, columns=list(frame.columns), mappings=mappings, missing_fields=missing_fields(present))

    def save_mapping(self, request: MappingRequest) -> MappingResponse:
        manifest = load_manifest(request.import_id)
        if not request.timestamp_column:
            raise ValueError("必须明确时间戳列")
        if not any(item.standard_tag and not item.standard_tag.startswith("__") for item in request.mappings) and not any(item.standard_tag == "__metric__" for item in request.mappings):
            raise ValueError("至少映射一个指标")
        # Parsing once here validates the timezone and catches unmapped units
        # before a mapping is advertised as reusable.
        frame, selected, _ = self._frame(manifest, request.sheet_name, request.header_rows)
        normalization = normalize_records(frame, request.mappings, request.timestamp_column, request.timezone, request.header_rows)
        if not normalization.records:
            raise ValueError("映射后没有可用记录，请检查时间戳、工艺单元和字段映射")
        manifest.selected_sheet = selected
        manifest.header_rows = request.header_rows
        manifest.timestamp_column = request.timestamp_column
        manifest.timezone = request.timezone
        manifest.status = "mapped"
        save_manifest(manifest)
        payload = request.model_dump(mode="json")
        atomic_json(processed_dir(request.import_id) / "mapping.json", payload)
        reusable: str | None = None
        if request.mapping_name:
            name = re.sub(r"[^\w.\-]", "_", request.mapping_name, flags=re.UNICODE)[:80]
            path = RUNTIME_MAPPINGS / f"{name}.json"
            atomic_json(path, payload)
            reusable = str(path.relative_to(DATA_ROOT.parent))
        mapped = sorted({item.standard_tag for item in request.mappings if item.standard_tag and not item.standard_tag.startswith("__")})
        if any(item.standard_tag == "__quality__" for item in request.mappings):
            mapped.append("quality_code")
        return MappingResponse(import_id=request.import_id, saved=True, mapping_version=manifest.mapping_version, reusable_mapping_path=reusable, mapped_fields=mapped, missing_fields=normalization.missing_fields)

    def mapping_names(self) -> list[str]:
        return sorted(path.stem for path in RUNTIME_MAPPINGS.glob("*.json"))

    def reusable_mapping(self, mapping_name: str, import_id: str) -> MappingRequest:
        load_manifest(import_id)
        safe = re.sub(r"[^\w.\-]", "_", mapping_name, flags=re.UNICODE)[:80]
        if not safe or safe != mapping_name:
            raise ValueError("映射名称无效")
        path = RUNTIME_MAPPINGS / f"{safe}.json"
        if not path.exists():
            raise KeyError("可复用映射不存在")
        request = MappingRequest.model_validate_json(path.read_text(encoding="utf-8"))
        return request.model_copy(update={"import_id": import_id})

    def _normalization(self, import_id: str) -> NormalizationResult:
        manifest = load_manifest(import_id)
        mapping_path = processed_dir(import_id) / "mapping.json"
        if not mapping_path.exists():
            raise ValueError("请先保存字段映射")
        request = MappingRequest.model_validate_json(mapping_path.read_text(encoding="utf-8"))
        if sha256_file(source_path(manifest)) != manifest.sha256:
            raise ValueError("原始文件已变化，请重新导入")
        frame, _, _ = self._frame(manifest, request.sheet_name, request.header_rows)
        return normalize_records(frame, request.mappings, request.timestamp_column, request.timezone, request.header_rows)

    def conversion_preview(self, import_id: str) -> dict[str, Any]:
        normalization = self._normalization(import_id)
        return {
            "import_id": import_id,
            "records": [item.model_dump(mode="json") for item in normalization.records[:60]],
            "quarantined_rows": len(normalization.quarantine),
            "transformations": [item.model_dump(mode="json") for item in normalization.transformations],
            "missing_fields": normalization.missing_fields,
        }

    def audit(self, import_id: str, max_alignment_seconds: float = 90, *, gateway_times=None) -> QualityReport:
        normalization = self._normalization(import_id)
        if gateway_times is not None:
            for item in normalization.records:
                item.gateway_first_seen = gateway_times[item.source_row]
        report = audit_quality(normalization, import_id, max_alignment_seconds)
        target = processed_dir(import_id)
        atomic_json(target / "normalized.pending.json", [item.model_dump(mode="json") for item in normalization.records])
        atomic_json(target / "audit.json", report.model_dump(mode="json"))
        (target / "audit.md").write_text(report_markdown(report), encoding="utf-8")
        (target / "audit.html").write_text(report_html(report), encoding="utf-8")
        quarantine = quarantine_dir(import_id)
        atomic_json(quarantine / "rows.json", [item.model_dump(mode="json") for item in normalization.quarantine])
        if normalization.quarantine:
            pd.DataFrame([{"source_row": item.source_row, "reason": item.reason, "raw": json.dumps(item.raw, ensure_ascii=False, default=str)} for item in normalization.quarantine]).to_csv(quarantine / "rows.csv", index=False, encoding="utf-8-sig")
        manifest = load_manifest(import_id)
        manifest.status = "audited"
        manifest.audit_checksums = artifact_hashes(import_id, pending=True)
        manifest.audit_grade = report.grade
        save_manifest(manifest)
        return report

    def audit_report(self, import_id: str, fmt: str = "json") -> Any:
        target = processed_dir(import_id)
        path = target / f"audit.{fmt}"
        if not path.exists():
            raise KeyError("请先执行数据质量审计")
        if fmt == "json":
            return QualityReport.model_validate_json(path.read_text(encoding="utf-8"))
        return path

    def standardize(self, import_id: str, site: str | None = None) -> StandardizeResponse:
        manifest = load_manifest(import_id)
        if manifest.status not in {"audited", "standardized"} or not manifest.audit_checksums:
            self.audit(import_id)
            manifest = load_manifest(import_id)
        if (artifact_hashes(import_id, pending=True) != manifest.audit_checksums or
                sha256_file(source_path(manifest)) != manifest.sha256):
            raise ValueError("文件自审计后已变化，请重新审计或重新导入")
        report = self.audit_report(import_id)
        records = json.loads((processed_dir(import_id) / "normalized.pending.json").read_text(encoding="utf-8"))
        if not records:
            raise ValueError("没有可用于回放的记录")
        target = processed_dir(import_id)
        atomic_json(target / "normalized.json", records)
        pd.DataFrame(records).to_csv(target / "normalized.csv", index=False, encoding="utf-8-sig")
        if site is not None:
            manifest.site = site.strip() or "未分配"
        manifest.revision = uuid.uuid4().hex
        manifest.record_count = len(records)
        manifest.first_sample = pd.Timestamp(records[0]["timestamp"]).to_pydatetime()
        manifest.last_sample = pd.Timestamp(records[-1]["timestamp"]).to_pydatetime()
        manifest.checksums = artifact_hashes(import_id)
        manifest.status = "standardized"
        save_manifest(manifest)
        return StandardizeResponse(import_id=import_id, standardized_records=len(records), output_path=str(target / "normalized.csv"), audit_report_path=str(target / "audit.html"), grade=report.grade, ready_for_replay=True)

    def normalized_records(self, import_id: str) -> list[dict]:
        path = processed_dir(import_id) / "normalized.json"
        if not path.exists():
            raise ValueError("请先确认标准化")
        return json.loads(path.read_text(encoding="utf-8"))

    def delete(self, import_id: str) -> None:
        # Validate the manifest before deleting anything; all paths are derived
        # from the validated opaque ID, never from a request filename.
        load_manifest(import_id)
        for path in (incoming_dir(import_id), processed_dir(import_id), quarantine_dir(import_id)):
            shutil.rmtree(path, ignore_errors=True)


ingestion_service = IngestionService()
