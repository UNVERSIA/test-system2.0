from __future__ import annotations

from typing import Any, Literal

from fastapi import Query, APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.simulation.schemas import ActionResponse, PlantState
from app.simulation.service import VirtualPlantService

from .schemas import (
    AuditRequest, ConversionPreviewResponse, DeleteResponse, DetectRequest,
    DetectResponse, ImportManifest, ImportRequest, MappingRequest, MappingResponse,
    NormalizedRecord, PreviewRequest, QualityReport, ReplaySeekRequest,
    ReplaySessionRequest, ReplaySessionResponse, ReplaySpeedRequest, SheetPreview,
    SheetsResponse, StandardizeResponse,
)
from .service import ingestion_service
from . import archive, batch_gas, periods, ledger
from .schemas import StandardizeRequest
from .gas import GasRequest, preview as gas_preview


def _call(operation):
    try:
        return operation()
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def create_ingestion_router(plant: VirtualPlantService) -> APIRouter:
    router = APIRouter(prefix="/api/virtual-plant/ingestion", tags=["virtual-plant-v2-data-readiness"])

    @router.post("/upload", response_model=ImportManifest)
    async def upload(file: UploadFile = File(...)):
        try:
            return ingestion_service.upload(file.filename or "", file.file)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            await file.close()

    @router.get("/archive/{import_id}/gas-outlets")
    def gas_outlets(import_id: str, revision: str):
        return _call(lambda: batch_gas.options(import_id, revision))

    @router.post("/archive/gas-report")
    def gas_report(payload: batch_gas.BatchQuery):
        return _call(lambda: batch_gas.analyze(payload))

    @router.get("/archive/{import_id}/ledgers")
    def ledgers(import_id: str, revision: str):
        return _call(lambda: ledger.attach(import_id, revision))

    @router.post("/archive/{import_id}/ledgers")
    def add_ledger(import_id: str, revision: str, file: UploadFile = File(...)):
        raw = file.file.read(ledger.MAX_BYTES + 1)
        return _call(lambda: ledger.attach(import_id, revision, raw))

    @router.post("/archive/compare-periods")
    def compare_periods(payload: periods.Study):
        return _call(lambda: periods.compare(payload))

    @router.get("/archive")
    def archive_list(site: str | None = None):
        return archive.catalogue(site)

    @router.get("/imports/{import_id}", response_model=ImportManifest)
    def manifest(import_id: str):
        from .provenance import load_manifest
        return _call(lambda: load_manifest(import_id))

    @router.get("/imports/{import_id}/sheets", response_model=SheetsResponse)
    def sheets(import_id: str):
        return _call(lambda: SheetsResponse(import_id=import_id, sheets=ingestion_service.sheets(import_id)))

    @router.post("/preview", response_model=SheetPreview)
    def preview(payload: PreviewRequest):
        return _call(lambda: ingestion_service.preview(payload))

    @router.post("/detect", response_model=DetectResponse)
    def detect(payload: DetectRequest):
        return _call(lambda: ingestion_service.detect(payload))

    @router.post("/mapping", response_model=MappingResponse)
    def mapping(payload: MappingRequest):
        return _call(lambda: ingestion_service.save_mapping(payload))

    @router.get("/mappings", response_model=list[str])
    def mapping_names():
        return _call(ingestion_service.mapping_names)

    @router.get("/mappings/{mapping_name}", response_model=MappingRequest)
    def reusable_mapping(mapping_name: str, import_id: str):
        return _call(lambda: ingestion_service.reusable_mapping(mapping_name, import_id))

    @router.post("/units/preview", response_model=ConversionPreviewResponse)
    def unit_preview(payload: ImportRequest):
        return _call(lambda: ingestion_service.conversion_preview(payload.import_id))

    @router.post("/audit", response_model=QualityReport)
    def audit(payload: AuditRequest):
        return _call(lambda: ingestion_service.audit(payload.import_id, payload.max_alignment_seconds))

    @router.post("/standardize", response_model=StandardizeResponse)
    def standardize(payload: StandardizeRequest):
        return _call(lambda: ingestion_service.standardize(payload.import_id, payload.site))

    @router.get("/imports/{import_id}/audit", response_model=None)
    def audit_report(import_id: str, fmt: Literal["json", "md", "html"] = "json") -> Any:
        result = _call(lambda: ingestion_service.audit_report(import_id, fmt))
        if isinstance(result, QualityReport):
            return result
        media = "text/html" if fmt == "html" else "text/markdown"
        return FileResponse(result, media_type=f"{media}; charset=utf-8", filename=f"data-quality-{import_id[:8]}.{fmt}")

    @router.delete("/imports/{import_id}", response_model=DeleteResponse)
    def delete_import(import_id: str):
        if plant.active_replay_import == import_id:
            plant.close_replay()
        return _call(lambda: DeleteResponse(import_id=import_id, deleted=ingestion_service.delete(import_id) is None))

    @router.post("/replay/sessions", response_model=ReplaySessionResponse)
    def create_replay(payload: ReplaySessionRequest):
        def create():
            batch = archive.verified_manifest(payload.import_id)
            bookmark = None
            if payload.resume:
                if payload.start or payload.end:
                    raise ValueError("恢复进度时不能重新指定时间范围")
                bookmark = archive.read_bookmark(batch)
                if not bookmark:
                    raise ValueError("无匹配的回放进度，请从头打开")
            records = [NormalizedRecord.model_validate(item) for item in ingestion_service.normalized_records(payload.import_id)]
            report = ingestion_service.audit_report(payload.import_id)
            if report.import_id != batch.import_id or (batch.revision and len(records) != batch.record_count):
                raise ValueError("回放记录与批次清单不一致")
            return plant.create_replay(payload.import_id, records, report, payload.start, payload.end,
                                       batch=batch, bookmark=bookmark)
        return _call(create)

    @router.get("/replay/session", response_model=ReplaySessionResponse)
    def replay_session():
        return _call(plant.replay_info)

    @router.get("/replay/state", response_model=PlantState)
    def replay_state():
        return _call(plant.current_state)

    @router.get("/replay/points/{sensor_id}")
    def point_history(sensor_id: str, session_id: str, limit: int = Query(120, ge=1, le=500)):
        engine = plant.replay_engine
        if engine is None:
            raise HTTPException(422, "请先打开上传回放")
        return _call(lambda: engine.point_history(session_id, sensor_id, limit))

    @router.post("/replay/gas-rate")
    def outlet_rate(payload: GasRequest):
        return _call(lambda: gas_preview(plant.replay_engine, payload))

    @router.post("/replay/play", response_model=ActionResponse)
    def play():
        return _call(lambda: ActionResponse(state=plant.start()))

    @router.post("/replay/pause", response_model=ActionResponse)
    def pause():
        return _call(lambda: ActionResponse(state=plant.pause()))

    @router.post("/replay/step", response_model=ActionResponse)
    def step():
        return _call(lambda: ActionResponse(state=plant.step(1)))

    @router.post("/replay/seek", response_model=ActionResponse)
    def seek(payload: ReplaySeekRequest):
        return _call(lambda: ActionResponse(state=plant.seek(payload.timestamp, payload.index)))

    @router.post("/replay/speed", response_model=ActionResponse)
    def speed(payload: ReplaySpeedRequest):
        return _call(lambda: ActionResponse(state=plant.set_speed(payload.speed)))

    @router.post("/replay/reset", response_model=ActionResponse)
    def reset():
        if not plant.replay_engine:
            raise HTTPException(422, "当前没有UPLOADED回放会话")
        return _call(lambda: ActionResponse(state=plant.reset()))

    @router.post("/replay/close", response_model=ActionResponse)
    def close():
        return _call(lambda: ActionResponse(state=plant.close_replay()))

    return router
