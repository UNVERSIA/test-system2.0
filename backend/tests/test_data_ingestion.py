from __future__ import annotations

import io
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.data_ingestion.alignment import align_methane_scada, assess_methane_prerequisites
from app.data_ingestion.mapping import normalize_records, suggest_mappings
from app.data_ingestion.provenance import incoming_dir, processed_dir, quarantine_dir
from app.data_ingestion.schemas import NormalizedRecord
from app.data_ingestion.units import UnitConversionError, convert_value
from app.main import app, virtual_plant


ROOT = Path(__file__).parents[2]
DEMO = ROOT / "data" / "demo" / "deidentified_runtime_demo.csv"
BASE = "/api/virtual-plant/ingestion"


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
        virtual_plant.close_replay()
        virtual_plant.reset()


def upload_demo(client: TestClient) -> str:
    with DEMO.open("rb") as stream:
        response = client.post(f"{BASE}/upload", files={"file": (DEMO.name, stream, "text/csv")})
    assert response.status_code == 200, response.text
    manifest = response.json()
    assert len(manifest["sha256"]) == 64
    assert manifest["source_classification"] == "DEIDENTIFIED_DEMO"
    return manifest["import_id"]


def detect_and_map(client: TestClient, import_id: str) -> None:
    detected = client.post(f"{BASE}/detect", json={"import_id": import_id})
    assert detected.status_code == 200, detected.text
    payload = detected.json()
    response = client.post(f"{BASE}/mapping", json={
        "import_id": import_id,
        "timestamp_column": payload["timestamp_column"],
        "timezone": "Asia/Shanghai",
        "mappings": payload["mappings"],
        "mapping_name": "test-deidentified-mapping",
    })
    assert response.status_code == 200, response.text
    assert response.json()["saved"] is True


def standardized(client: TestClient) -> tuple[str, dict]:
    import_id = upload_demo(client)
    detect_and_map(client, import_id)
    audited = client.post(f"{BASE}/audit", json={"import_id": import_id})
    assert audited.status_code == 200, audited.text
    response = client.post(f"{BASE}/standardize", json={"import_id": import_id})
    assert response.status_code == 200, response.text
    assert response.json()["ready_for_replay"] is True
    return import_id, audited.json()


def test_csv_chinese_full_ingestion_and_audit(client):
    import_id, report = standardized(client)
    assert report["normalized_records"] == 90
    assert report["quarantined_rows"] == 0
    assert report["missing_rate"] > 0
    assert report["quality_code_distribution"]["BAD"] > 0
    assert report["methane_prerequisites"]["calculation_allowed"] is False
    assert report["interpolation_applied"] is False
    assert report["missing_values_filled_with_zero"] is False
    assert report["abnormal_values_deleted"] is False
    assert client.get(f"{BASE}/imports/{import_id}/audit", params={"fmt": "html"}).status_code == 200
    assert client.get(f"{BASE}/imports/{import_id}/audit", params={"fmt": "md"}).status_code == 200
    assert "test-deidentified-mapping" in client.get(f"{BASE}/mappings").json()
    reused = client.get(f"{BASE}/mappings/test-deidentified-mapping", params={"import_id": import_id})
    assert reused.status_code == 200, reused.text
    assert reused.json()["import_id"] == import_id
    assert reused.json()["timestamp_column"] == "时间戳"
    client.delete(f"{BASE}/imports/{import_id}")


def test_xlsx_multisheet_and_multilevel_headers(client, tmp_path):
    path = tmp_path / "deidentified.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "运行数据"
    sheet.append(["时间戳", "好氧池", "厌氧池"])
    sheet.append(["", "DO", "甲烷"])
    sheet.append(["2025-01-01 08:00:00", 2.1, 1.2])
    sheet.append(["2025-01-01 08:01:00", 2.0, 1.4])
    workbook.create_sheet("说明").append(["仅脱敏测试"])
    workbook.save(path)
    with path.open("rb") as stream:
        uploaded = client.post(f"{BASE}/upload", files={"file": (path.name, stream, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    import_id = uploaded.json()["import_id"]
    assert set(uploaded.json()["sheets"]) == {"运行数据", "说明"}
    preview = client.post(f"{BASE}/preview", json={"import_id": import_id, "sheet_name": "运行数据", "header_rows": 2})
    assert preview.status_code == 200, preview.text
    assert preview.json()["columns"] == ["时间戳", "好氧池.DO", "厌氧池.甲烷"]
    detected = client.post(f"{BASE}/detect", json={"import_id": import_id, "header_rows": 2}).json()
    mapped = client.post(f"{BASE}/mapping", json={"import_id": import_id, "header_rows": 2, "timestamp_column": "时间戳", "mappings": detected["mappings"]})
    assert mapped.status_code == 200, mapped.text
    audit = client.post(f"{BASE}/audit", json={"import_id": import_id})
    assert audit.json()["normalized_records"] == 4
    client.delete(f"{BASE}/imports/{import_id}")


def test_long_table_gb18030_and_unit_conversion(client, tmp_path):
    path = tmp_path / "long.csv"
    frame = pd.DataFrame([
        {"时间戳": "2025-01-01 08:00", "工艺单元": "好氧池", "标准点位": "DO", "数值": 0.002, "原单位": "g/L", "质量码": "GOOD"},
        {"时间戳": "2025-01-01 08:01", "工艺单元": "好氧池", "标准点位": "DO", "数值": "", "原单位": "g/L", "质量码": "BAD"},
    ])
    frame.to_csv(path, index=False, encoding="gb18030")
    with path.open("rb") as stream:
        uploaded = client.post(f"{BASE}/upload", files={"file": ("..\\..\\safe-name.csv", stream, "text/csv")})
    assert uploaded.status_code == 200, uploaded.text
    import_id = uploaded.json()["import_id"]
    detected = client.post(f"{BASE}/detect", json={"import_id": import_id}).json()
    assert detected["layout"] == "long"
    mapped = client.post(f"{BASE}/mapping", json={"import_id": import_id, "timestamp_column": "时间戳", "mappings": detected["mappings"]})
    assert mapped.status_code == 200, mapped.text
    converted = client.post(f"{BASE}/units/preview", json={"import_id": import_id}).json()
    assert converted["records"][0]["value"] == pytest.approx(2)
    assert converted["records"][1]["value"] is None
    assert converted["transformations"]
    client.delete(f"{BASE}/imports/{import_id}")


def test_controlled_units_and_dimension_errors():
    assert convert_value("flow", 10, "m³/h")[0] == 240
    assert convert_value("ch4_concentration", 10000, "ppm")[0] == pytest.approx(1)
    assert convert_value("temperature", 32, "°F")[0] == pytest.approx(0)
    assert convert_value("DO", None, "mg/L")[0] is None
    with pytest.raises(UnitConversionError):
        convert_value("DO", 1, "m³/d")
    with pytest.raises(UnitConversionError):
        convert_value("dosing", 1, "L/h")
    with pytest.raises(UnitConversionError):
        convert_value("flow", "not-a-number", "m³/d")


def test_quality_duplicate_missing_out_of_range_and_timezone():
    frame = pd.DataFrame({
        "时间戳": ["2025-01-01 08:02", "2025-01-01 08:01", "2025-01-01 08:01", "bad"],
        "好氧池.DO(mg/L)": [2.0, None, 99.0, 2.1],
    })
    mappings, timestamp, _ = suggest_mappings(frame.columns)
    result = normalize_records(frame, mappings, timestamp, "Asia/Shanghai")
    from app.data_ingestion.quality import audit_quality
    report = audit_quality(result, "0" * 32)
    assert report.duplicate_timestamps == 1
    assert report.out_of_order_timestamps == 1
    assert report.out_of_range_values == 1
    assert report.quarantined_rows == 1
    assert report.timestamp_parse_rate == pytest.approx(0.75)
    assert report.continuous_missing_periods
    assert report.missing_values_filled_with_zero is False


def _record(minute: int, tag: str, value: float) -> NormalizedRecord:
    return NormalizedRecord(timestamp=datetime(2025, 1, 1, 0, minute, tzinfo=timezone.utc), unit_id="odor_system", standard_tag=tag, value=value, unit="%vol" if tag == "ch4_concentration" else None, source_row=minute + 1)


def test_tdlas_alignment_and_emission_prerequisites():
    methane = [_record(0, "ch4_concentration", 0.2), _record(10, "ch4_concentration", 0.3)]
    flow = _record(0, "gas_flow", 800)
    flow.timestamp = flow.timestamp.replace(second=20)
    aligned = align_methane_scada([methane[0], flow], 30)
    assert aligned.matched_records == 1
    assert aligned.nearest_time_differences_s == [20]
    assert "偏移" in aligned.clock_offset_hint
    assert assess_methane_prerequisites([methane[0]]).calculation_allowed is False
    complete = [methane[0], flow, _record(0, "gas_temperature", 25), _record(0, "gas_pressure", 101.3)]
    prerequisites = assess_methane_prerequisites(complete, "peer-reviewed-test-reference", "verified")
    # A formula reference cannot authorize mismatched times or unspecified outlets.
    assert prerequisites.data_complete is False
    assert prerequisites.calculation_allowed is False


def test_replay_controls_history_and_demo_isolation(client):
    import_id, _ = standardized(client)
    created = client.post(f"{BASE}/replay/sessions", json={"import_id": import_id})
    assert created.status_code == 200, created.text
    assert created.json()["record_timestamps"] == 10
    state = client.get("/api/virtual-plant/state").json()
    assert state["data_mode"] == "UPLOADED"
    assert state["total_inflow_m3_d"] == 12000
    coarse = next(unit for unit in state["units"] if unit["unit_id"] == "coarse_screen")
    assert coarse["level_pct"] is None
    assert coarse["metric_availability"]["COD"] == "no_sensor"
    assert client.post("/api/virtual-plant/step", json={"steps": 1}).json()["state"]["simulation_minute"] == 1
    sought = client.post(f"{BASE}/replay/seek", json={"index": 6}).json()["state"]
    anaerobic = next(unit for unit in sought["units"] if unit["unit_id"] == "anaerobic_tank")
    assert anaerobic["methane_mg_l"] == pytest.approx(4.2)
    assert any(alarm["id"] == "methane:anaerobic_tank" for alarm in sought["alarms"])
    history = client.get("/api/virtual-plant/history/anaerobic_tank").json()
    assert len(history) == 7
    assert history[-1]["timestamp"] == sought["timestamp"]
    assert client.post(f"{BASE}/replay/speed", json={"speed": 60}).json()["state"]["speed"] == 60
    assert client.post(f"{BASE}/replay/play").json()["state"]["running"] is True
    time.sleep(0.03)
    assert client.post(f"{BASE}/replay/pause").json()["state"]["running"] is False
    reset = client.post(f"{BASE}/replay/reset").json()["state"]
    assert reset["replay"]["index"] == 0
    assert client.post("/api/virtual-plant/scenario", json={"scenario_id": "normal"}).status_code == 422
    assert client.patch("/api/virtual-plant/units/aerobic_tank/equipment/blower_main", json={"status": "off"}).status_code == 422
    assert client.post("/api/virtual-plant/snapshots", json={"name": "forbidden-uploaded"}).status_code == 422
    assert client.post("/api/virtual-plant/snapshots/restore", json={"snapshot_id": "missing"}).status_code == 422
    closed = client.post(f"{BASE}/replay/close").json()["state"]
    assert closed["data_mode"] == "DEMO"
    assert closed["scenario_id"] == "normal"
    assert closed["units"][0]["level_pct"] is not None
    client.delete(f"{BASE}/imports/{import_id}")


def test_file_security_hash_and_delete(client):
    response = client.post(f"{BASE}/upload", files={"file": ("macro.xlsm", b"bad", "application/octet-stream")})
    assert response.status_code == 422
    import_id = upload_demo(client)
    manifest = client.get(f"{BASE}/imports/{import_id}").json()
    assert manifest["stored_filename"] == "source.csv"
    assert ".." not in manifest["original_filename"]
    assert len(manifest["sha256"]) == 64
    assert client.delete(f"{BASE}/imports/{import_id}").json()["deleted"] is True
    assert not incoming_dir(import_id).exists()
    assert not processed_dir(import_id).exists()
    assert not quarantine_dir(import_id).exists()


def test_upload_size_limit(client, monkeypatch):
    from app.data_ingestion import service
    monkeypatch.setattr(service, "MAX_UPLOAD_BYTES", 10)
    response = client.post(f"{BASE}/upload", files={"file": ("large.csv", b"12345678901", "text/csv")})
    assert response.status_code == 422

def test_metered_outlet_isolation_and_preview(client):
    from app.data_ingestion.quality import audit_quality
    data = pd.DataFrame({
        "时间": ["2026-01-01 09:00"] * 5 + ["2026-01-01 09:01"],
        "工艺单元": ["除臭系统"] * 6,
        "测点位置": ["A", "A", "A", "A", "B", "A"],
        "测点": ["CH4-A", "Q-A", "T-A", "P-A", "CH4-B", "CH4-A"],
        "指标": ["甲烷浓度", "气体流量", "气体温度", "气体压力", "甲烷浓度", "甲烷浓度"],
        "单位": ["ppm", "m³/h", "K", "Pa", "ppm", "ppm"],
        "数值": [1000, 1000, 273.15, 101325, 800, 1200],
        "质量码": ["GOOD"] * 6,
    })
    mappings, timestamp, layout = suggest_mappings(data.columns)
    assert layout == "long"
    result = normalize_records(data, mappings, timestamp, "Asia/Shanghai")
    assert len(result.records) == 6
    report = audit_quality(result, "0" * 32)
    assert report.duplicate_timestamps == 0
    assert not report.methane_prerequisites.data_complete
    session = virtual_plant.create_replay("0" * 32, result.records, report)
    unit = next(u for u in virtual_plant.current_state().units if u.unit_id == "odor_system")
    assert unit.methane_concentration is None
    assert {s.source_tag for s in unit.sensors if s.metric == "ch4_concentration"} == {"CH4-A", "CH4-B"}
    point = next(s for s in unit.sensors if s.source_tag == "CH4-A")
    trace_url = BASE + "/replay/points/" + point.id
    params = {"session_id": session.session_id}
    trace = client.get(trace_url, params=params).json()
    assert trace["sample_count"] == 1
    assert trace["records"][0]["source_unit"] == "ppm"
    assert trace["records"][0]["value"] == pytest.approx(0.1)
    assert client.get(trace_url, params={"session_id": "expired"}).status_code == 422
    virtual_plant.step()
    trace = client.get(trace_url, params={**params, "limit": 1}).json()
    assert trace["sample_count"] == 2 and len(trace["records"]) == 1
    assert trace["records"][0]["value"] == pytest.approx(0.12)
    flow = next(s for s in unit.sensors if s.source_tag == "Q-A")
    assert client.get(BASE + "/replay/points/" + flow.id, params=params).json()["sample_count"] == 1
    virtual_plant.seek(index=0)
    assert client.get(trace_url, params=params).json()["sample_count"] == 1
    url = BASE + "/replay/gas-rate"
    body = dict(session_id=session.session_id, timestamp=session.start.isoformat(), unit_id="odor_system", location="A")
    assert client.post(url, json=body).json()["kg_ch4_h"] is None
    body["confirmed_dry_absolute"] = True
    estimate = client.post(url, json=body).json()
    assert estimate["issues"] == []
    assert estimate["kg_ch4_h"] == pytest.approx(0.71574, rel=0.0002)
    assert len(estimate["sources"]) == 4
    for change in [{"location":"B"}, {"timestamp":session.end.isoformat()}, {"unit_id":"aerobic_tank"}]:
        res = client.post(url, json={**body, **change}).json()
        assert res["issues"] and res["kg_ch4_h"] is None
    assert client.post(url, json={**body, "session_id":"old"}).status_code == 422


def test_gas_basis_and_quality_guard():
    from app.data_ingestion.gas import check
    assert convert_value("gas_flow", 200, "Nm³/h")[1] == "Nm³/h"
    row = _record(0, "gas_flow", 200)
    row.source_unit = row.unit = "Nm³/h"
    row.quality_code = "GOOD"
    assert "gas_flow" not in check([row], "A")[1]
    row.source_unit = row.unit = "m³/h"
    row.quality_code = "BAD"
    assert "gas_flow" not in check([row], "A")[1]
    row.quality_code = "GOOD"
    assert "gas_flow" not in check([row, row], "A")[1]
    assert check([row], "A")[1]["gas_flow"] == 200


def test_archive_restart_range_integrity_and_revision(client, monkeypatch, tmp_path):
    from fastapi import FastAPI
    from app.data_ingestion import provenance, service
    from app.data_ingestion.routes import create_ingestion_router
    from app.simulation.service import VirtualPlantService

    for name in ("PROCESSED", "INCOMING", "QUARANTINE"):
        monkeypatch.setattr(provenance, name, tmp_path / name)
    monkeypatch.setattr(service, "RUNTIME_MAPPINGS", tmp_path / "mappings")
    monkeypatch.setattr(service, "DATA_ROOT", tmp_path)
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / DEMO.name).write_bytes(DEMO.read_bytes())
    uid, _ = standardized(client)
    batch = {"import_id": uid, "site": " 北区 "}
    assert client.post(BASE + "/standardize", json=batch).is_success
    assert client.get(BASE + "/archive", params={"site":"南区"}).json()["items"] == []
    request = {"import_id": uid}
    initial = client.post(BASE + "/replay/sessions", json=request).json()
    start = datetime.fromisoformat(initial["start"].replace("Z", "+00:00"))
    window = {**request, "start": (start + timedelta(minutes=1)).isoformat(),
              "end": (start + timedelta(minutes=7)).isoformat()}
    previous = client.post(BASE + "/replay/sessions", json=window).json()
    assert previous["record_timestamps"] == 7
    client.post(BASE + "/replay/seek", json={"index": 4})
    state = client.post(BASE + "/replay/seek", json={"index": 2}).json()["state"]
    assert state["replay"]["progress_saved"]
    assert state["replay"]["site"] == "北区"
    virtual_plant.close_replay()
    fresh = FastAPI()
    fresh.include_router(create_ingestion_router(VirtualPlantService()))
    with TestClient(fresh) as restarted:
        listing = restarted.get(BASE + "/archive", params={"site":"北区"}).json()["items"]
        assert len(listing) == 1 and listing[0]["record_count"] == 90
        assert listing[0]["bookmark"]["timestamp"] == state["timestamp"]
        resume = {**request, "resume": True}
        current = restarted.post(BASE + "/replay/sessions", json=resume).json()
        assert current["session_id"] != previous["session_id"]
        assert current["record_timestamps"] == 7
        restored = restarted.get(BASE + "/replay/state").json()
        assert restored["units"] == state["units"]
        assert restored["replay"]["index"] == 2
        assert restored["running"] is False
        target = processed_dir(uid) / "normalized.json"
        original = target.read_bytes()
        target.write_bytes(b"[]")
        assert restarted.post(BASE + "/replay/sessions", json=resume).status_code == 422
        assert restarted.get(BASE + "/replay/session").json() == current
        target.write_bytes(original)
        assert restarted.post(BASE + "/standardize", json=batch).is_success
        assert restarted.post(BASE + "/replay/sessions", json=resume).status_code == 422
        (processed_dir(uid) / "normalized.pending.json").write_bytes(b"[]")
        failed = restarted.post(BASE + "/standardize", json=batch)
        assert failed.status_code == 422 and "审计后" in failed.json()["detail"]
        assert restarted.delete(BASE + "/imports/" + uid).is_success
        assert not restarted.get(BASE + "/archive").json()["items"]


def test_incremental_replay_history_limit_and_rewind(monkeypatch):
    from app.simulation.replay import ReplayEngine
    from types import SimpleNamespace
    base = _record(0, "methane", 0.1)
    samples = [base.model_copy(update={
        "timestamp": base.timestamp + timedelta(minutes=i),
        "source_row": i + 1, "unit": "mg/L", "value": i / 1000,
    }) for i in range(1010)]
    engine = ReplayEngine(virtual_plant.demo.config, "0" * 32, samples,
                          SimpleNamespace(grade="B", replay_anomaly_timestamps=[]))
    applied = []
    original = engine._apply
    def capture(row):
        applied.append(row.source_row)
        original(row)
    monkeypatch.setattr(engine, "_apply", capture)
    engine.seek(index=1008)
    engine.step()
    assert applied == list(range(2, 1011))
    history = engine.history("odor_system", 1000)
    assert len(history) == 1000 and history[0].timestamp == samples[10].timestamp
    assert history[-1].methane_mg_l == samples[-1].value
    engine.seek(index=1)
    assert len(engine.history("odor_system")) == 2
    assert engine.units["odor_system"].methane_mg_l == samples[1].value


def test_water_methane_not_repeated_or_graded_on_gas_only_and_bad_frames(client):
    from app.data_ingestion.quality import audit_quality
    data = pd.DataFrame({
        "时间": ["2026-01-01 09:00","2026-01-01 09:01","2026-01-01 09:02","2026-01-01 09:03"],
        "工艺单元": ["厌氧池"]*4, "测点位置":["A"]*4,
        "测点":["W","G","W","W"], "指标":["甲烷","甲烷浓度","甲烷","甲烷"],
        "单位":["mg/L","ppm","mg/L","mg/L"], "数值":[4.2,1000,5.1,0],
        "质量码":["GOOD","GOOD","BAD","GOOD"],
    })
    mappings, timestamp, _ = suggest_mappings(data.columns)
    result = normalize_records(data, mappings, timestamp, "Asia/Shanghai")
    report = audit_quality(result, "0"*32)
    virtual_plant.create_replay("0"*32,result.records,report)
    for index, risk in enumerate(["critical","unknown","unknown","normal"]):
        state = client.post(f"{BASE}/replay/seek",json={"index":index}).json()["state"]
        unit = next(u for u in state["units"] if u["unit_id"]=="anaerobic_tank")
        assert unit["methane_risk"]==risk
        if index==1:
            assert unit["methane_mg_l"]==4.2 and unit["methane_concentration"]==pytest.approx(.1)
        if index==2:
            assert any(a["id"].startswith("quality:") for a in state["alarms"])
        assert sum(a["id"]=="methane:anaerobic_tank" for a in state["events"])==1
    history = virtual_plant.history("anaerobic_tank",120)
    assert [p.methane_mg_l for p in history]==[4.2,None,5.1,0.]
    assert [p.methane_quality_code for p in history]==["GOOD",None,"BAD","GOOD"]


def test_asynchronous_history_keeps_raw_quality_without_forward_fill(client):
    from types import SimpleNamespace
    from app.simulation.replay import ReplayEngine

    def sample(minute, tag, value, quality="GOOD", source="A"):
        return _record(minute, tag, value).model_copy(update={
            "unit_id": "coarse_screen", "quality_code": quality, "source_tag": source,
        })

    samples = [sample(0, "level", 51), sample(0, "flow", 130), sample(0, "COD", 230),
               sample(1, "DO", 1.1, "BAD"), sample(9, "level", 0, "UNKNOWN"),
               sample(9, "DO", 0), sample(9, "COD", 90, "INVALID")]
    report = SimpleNamespace(grade="B", replay_anomaly_timestamps=[])
    engine = ReplayEngine(virtual_plant.demo.config, "0" * 32, samples, report)
    engine.seek(index=2)
    first, middle, last = engine.history("coarse_screen", 120)
    assert first.inflow_m3_d == first.outflow_m3_d == 130
    assert first.flow_quality_code == "GOOD" and first.do_mg_l is None
    assert middle.level_pct is middle.cod_mg_l is middle.outflow_m3_d is middle.inflow_m3_d is None
    assert middle.level_quality_code is middle.cod_quality_code is middle.flow_quality_code is None
    assert middle.do_mg_l == 1.1 and middle.do_quality_code == "BAD"
    assert last.level_pct == last.do_mg_l == 0 and last.level_quality_code == "UNKNOWN"
    assert last.cod_mg_l == 90 and last.cod_quality_code == "INVALID"
    assert engine.units["coarse_screen"].outflow_m3_d == 130
    assert engine.current_state().total_inflow_m3_d is None
    assert engine.seek(index=0).total_inflow_m3_d == 130
    engine.seek(index=0)
    engine.seek(index=2)
    assert engine.history("coarse_screen", 120) == [first, middle, last]
    samples.append(sample(10, "DO", 3, source="B"))
    engine = ReplayEngine(virtual_plant.demo.config, "0" * 32, samples, report)
    engine.seek(index=3)
    assert all(p.do_mg_l is None and p.do_quality_code is None for p in engine.history("coarse_screen", 120))


def test_equipment_episodes_survive_held_frames_conflicts_and_rewind(client):
    from types import SimpleNamespace
    from app.simulation.replay import ReplayEngine

    def status(minute, value, quality="GOOD", tag="A", unit="blower_house", device=None):
        return _record(minute, "equipment_status", 0).model_copy(update={
            "unit_id": unit, "value": None, "status_value": value, "quality_code": quality,
            "source_tag": tag, "equipment_id": device,
        })

    samples = [
        status(0, "fault"), _record(1, "temperature", 23), status(2, "fault"),
        status(3, "on", "BAD"), status(4, "on"), status(4, "off", tag="B"),
        status(5, "fault"), status(6, "maintenance"), status(7, "off"),
        status(8, "fault"), status(9, "on"),
        status(10, "fault", unit="mbr_tank"),
        status(11, "fault", unit="mbr_tank", device="mbr_backwash_1"),
    ]
    engine = ReplayEngine(virtual_plant.demo.config, "0" * 32, samples,
                          SimpleNamespace(grade="B", replay_anomaly_timestamps=[]))

    def blower(state):
        return next(u for u in state.units if u.unit_id == "blower_house").equipment[0]

    held = engine.seek(index=1)
    assert blower(held).status_sampled_at == samples[0].timestamp
    for i in range(2, 6):
        state = engine.seek(index=i)
        assert [a.timestamp for a in state.alarms if a.id == "equipment:blower_main"] == [samples[0].timestamp]
        assert sum(a.id == "equipment:blower_main" for a in state.events) == 1
        if i in (3, 4):
            assert blower(state).status == "unknown"
    assert any(a.id == "conflict:blower_main" for a in state.events)
    assert engine.seek(index=6).alarms[0].severity == "warning"
    assert not engine.seek(index=7).alarms
    assert engine.seek(index=8).alarms[0].timestamp == samples[9].timestamp
    state = engine.seek(index=10)
    assert not state.alarms and state.events[-1].id.startswith("unbound:")
    assert [a.simulation_minute for a in state.events if a.id.startswith("equipment")] == [0, 6, 7, 8, 9]
    final = engine.seek(index=11)
    assert [a.id for a in final.alarms] == ["equipment:mbr_backwash_1"]
    assert len(engine.seek(index=0).events) == 1
    assert engine.seek(index=11).events == final.events
