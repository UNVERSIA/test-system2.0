from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..storage import DATA as DATA_ROOT
from .schemas import ImportManifest


ROOT = Path(__file__).resolve().parents[3]
INCOMING = DATA_ROOT / "incoming"
PROCESSED = DATA_ROOT / "processed"
QUARANTINE = DATA_ROOT / "quarantine"
RUNTIME_MAPPINGS = DATA_ROOT / "mappings" / "runtime"
IMPORT_ID = re.compile(r"^[a-f0-9]{32}$")
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def safe_filename(filename: str | None) -> str:
    if not filename:
        raise ValueError("文件名不能为空")
    basename = filename.replace("\\", "/").split("/")[-1].strip()
    basename = re.sub(r"[^\w.\-]", "_", basename, flags=re.UNICODE)
    basename = basename.lstrip(".")[:120]
    if not basename or basename in {".", ".."}:
        raise ValueError("文件名无效")
    return basename


def validate_import_id(import_id: str) -> str:
    if not IMPORT_ID.fullmatch(import_id):
        raise ValueError("导入ID无效")
    return import_id


def processed_dir(import_id: str) -> Path:
    validate_import_id(import_id)
    path = (PROCESSED / import_id).resolve()
    if PROCESSED.resolve() not in path.parents:
        raise ValueError("路径越界")
    return path


def incoming_dir(import_id: str) -> Path:
    validate_import_id(import_id)
    path = (INCOMING / import_id).resolve()
    if INCOMING.resolve() not in path.parents:
        raise ValueError("路径越界")
    return path


def quarantine_dir(import_id: str) -> Path:
    validate_import_id(import_id)
    path = (QUARANTINE / import_id).resolve()
    if QUARANTINE.resolve() not in path.parents:
        raise ValueError("路径越界")
    return path


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_manifest(manifest: ImportManifest) -> None:
    atomic_json(processed_dir(manifest.import_id) / "manifest.json", manifest.model_dump(mode="json"))


def load_manifest(import_id: str) -> ImportManifest:
    path = processed_dir(import_id) / "manifest.json"
    if not path.exists():
        raise KeyError("导入记录不存在")
    result = ImportManifest.model_validate_json(path.read_text(encoding="utf-8"))
    if result.import_id != import_id or result.stored_filename not in {"source.csv", "source.xlsx"}:
        raise ValueError("批次清单与目录不匹配")
    return result


def source_path(manifest: ImportManifest) -> Path:
    path = incoming_dir(manifest.import_id) / manifest.stored_filename
    if not path.exists():
        raise FileNotFoundError("原始上传文件不存在")
    return path


def new_manifest(filename: str, size: int, digest: str, sheets: list[str], classification: str = "UNVERIFIED_UPLOAD") -> ImportManifest:
    safe = safe_filename(filename)
    return ImportManifest(
        import_id=uuid.uuid4().hex,
        original_filename=safe,
        stored_filename=f"source{Path(safe).suffix.lower()}",
        sha256=digest,
        size_bytes=size,
        imported_at=datetime.now(timezone.utc),
        sheets=sheets,
        source_classification=classification,
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
