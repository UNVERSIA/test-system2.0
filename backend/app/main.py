from __future__ import annotations

from contextlib import asynccontextmanager
from threading import Thread
from . import access, methane
import io
import json
import math
import os
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from dotenv import load_dotenv
from fastapi import Query, Request, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
GITHUB = ROOT / "GitHub"
load_dotenv(ROOT / "backend" / ".env")
from . import storage
from .data_ingestion import gateway_batch, monitor, preflight, shadow_period, shift
if str(GITHUB) not in sys.path:
    sys.path.insert(0, str(GITHUB))

from carbon_calculator import CarbonCalculator
from data_simulator import DataSimulator
from factor_database import CarbonFactorDatabase
from optimization_engine import OptimizationEngine
from .data_adapter import detect_and_convert_data
from .data_ingestion.routes import create_ingestion_router
from .simulation.service import VirtualPlantService
from .simulation.schemas import (
    ActionResponse as SimulationActionResponse,
    AlarmState as SimulationAlarmState,
    EquipmentUpdateRequest,
    FormulaRecord,
    HistoryPoint,
    PlantConfig,
    PlantState,
    ProcessUnitUpdateRequest,
    ScenarioDefinition,
    ScenarioRequest as SimulationScenarioRequest,
    SnapshotRequest,
    SnapshotResponse,
    SnapshotRestoreRequest,
    SpeedRequest,
    StepRequest,
    UnitDetailResponse,
)

from . import forecast

try:
    from coze_api import CozeAPI
except Exception:
    CozeAPI = None

try:
    from game_levels import GAME_LEVELS
except Exception:
    GAME_LEVELS = []

@asynccontextmanager
async def lifespan(application: FastAPI):
    policy = access.configured()
    application.state.access = policy
    storage.check_site(storage.DATA, policy.site if policy else None)
    collector = monitor.configured(virtual_plant.demo.config.units, policy.site if policy else None)
    application.state.monitor = collector
    if collector:
        worker = Thread(target=collector.run, name="gateway-reader", daemon=True)
        worker.start()
        shadow_worker = Thread(target=collector.run_shadow, name="outlet-shadow", daemon=True)
        shadow_worker.start()
    try:
        yield
    finally:
        if collector:
            collector.stop.set()
            worker.join(timeout=3)
            shadow_worker.join(timeout=3)
        application.state.monitor = None
        application.state.access = None


app = FastAPI(lifespan=lifespan, title="污水处理甲烷监测调控与智慧科普系统 API", version="1.0.0")
access.install(app)
app.include_router(methane.router)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

if os.getenv("WATER_DATA_DIR") or (storage.DATA / "station.json").exists():
    _initial_policy = access.configured()
    storage.check_site(storage.DATA, _initial_policy.site if _initial_policy else None)
    del _initial_policy
factor_db = CarbonFactorDatabase(str(storage.DATA / "carbon_factors.db"))
calculator = CarbonCalculator(factor_db)
virtual_plant = VirtualPlantService()
app.include_router(create_ingestion_router(virtual_plant))


@app.get("/api/virtual-plant/monitor")
def monitor_view(tag: str | None = None, pending: bool = False,
                 before: int | None = Query(None, gt=0, le=2**63-1)):
    collector = getattr(app.state, "monitor", None)
    if collector is None:
        return {"status": "disabled", "points": [], "history": []}
    return collector.view(tag, pending=pending, before=before)


@app.post("/api/virtual-plant/monitor/preflight")
async def gateway_preflight(request: Request, register_bytes: int = Query(ge=1, le=preflight.LIMIT)):
    # Two contiguous UTF-8 files, split at the original byte boundary. No multipart spool.
    from starlette.concurrency import run_in_threadpool
    body = bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>register_bytes+preflight.LIMIT:
            raise HTTPException(413, "快照超过 1 MiB")
        body.extend(chunk)
    if len(body)<=register_bytes:
        raise HTTPException(400, "文件不完整")
    policy = getattr(app.state,"access",None)
    return await run_in_threadpool(preflight.inspect, bytes(body[:register_bytes]), bytes(body[register_bytes:]),
                                   {u.id for u in virtual_plant.demo.config.units}, policy.site if policy else None)


@app.post("/api/virtual-plant/monitor/shadow-period")
def period_review(payload: shadow_period.Query):
    collector = getattr(app.state, "monitor", None)
    if not collector:
        raise HTTPException(409, "网关不可用")
    try:
        return shadow_period.report(collector, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, monitor.sqlite3.Error, KeyError, TypeError) as exc:
        raise HTTPException(503, "试预测记录不可用，请核查网关缓存") from exc


@app.post("/api/virtual-plant/monitor/archive")
def freeze_outlet(payload: gateway_batch.Freeze):
    collector = getattr(app.state, "monitor", None)
    if not collector:
        raise HTTPException(409, "网关不可用")
    try:
        return gateway_batch.freeze(collector, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, monitor.sqlite3.Error) as exc:
        raise HTTPException(503, "归档存储不可用") from exc


@app.get("/api/virtual-plant/monitor/shift")
def shift_report(request: Request, start: datetime, revision: str, end: datetime | None = None):
    if not getattr(request.state, "user", None):
        raise HTTPException(403, "需要授权值班账号")
    collector = getattr(app.state, "monitor", None)
    if not collector:
        raise HTTPException(409, "网关不可用")
    try:
        return shift.report(collector, revision, start, end)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except monitor.sqlite3.Error as exc:
        raise HTTPException(503, "交接记录不可用") from exc


@app.post("/api/virtual-plant/monitor/review")
def review_event(payload: monitor.Review, request: Request):
    user = getattr(request.state, "user", None)
    collector = getattr(app.state, "monitor", None)
    if not user or user.role not in {"operator", "admin"}:
        raise HTTPException(403, "签收需要授权值班账号")
    if not collector:
        raise HTTPException(409, "网关不可用")
    try:
        return collector.review(payload, user.name)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except monitor.sqlite3.Error as exc:
        raise HTTPException(503, "无法保存复核记录") from exc


class RecordsRequest(BaseModel):
    records: list[dict[str, Any]] = Field(default_factory=list)


class MetricsRequest(RecordsRequest):
    tech_applied: list[str] = Field(default_factory=list)


class OptimizationRequest(RecordsRequest):
    target_reduction: float = 0.1


class ScenarioRequest(RecordsRequest):
    scenario: dict[str, float] = Field(default_factory=dict)


class PredictionRequest(RecordsRequest):
    months: int = Field(default=12, ge=1, le=60)


class TechnologyRequest(RecordsRequest):
    tech_list: list[str] = Field(default_factory=list)
    water_flow: float = 10000


class FactorUpdate(BaseModel):
    factor_type: str
    factor_value: float
    unit: str
    region: str = "中国"
    effective_date: str
    expiry_date: str | None = None
    data_source: str = "用户输入"
    description: str = ""
    change_reason: str = "手动更新"


class UnitUpdate(BaseModel):
    water_flow: float | None = Field(default=None, ge=0)
    energy: float | None = Field(default=None, ge=0)
    enabled: bool | None = None
    TN_in: float | None = Field(default=None, ge=0)
    TN_out: float | None = Field(default=None, ge=0)
    COD_in: float | None = Field(default=None, ge=0)
    COD_out: float | None = Field(default=None, ge=0)
    PAC: float | None = Field(default=None, ge=0)
    PAM: float | None = Field(default=None, ge=0)
    methane_concentration: float | None = Field(default=None, ge=0)
    level: float | None = Field(default=None, ge=0)
    temperature: float | None = None
    pH: float | None = None


UNITS: dict[str, dict[str, Any]] = {
    "粗格栅": {"water_flow": 10000.0, "energy": 1500.0, "emission": 450.0, "enabled": True},
    "提升泵房": {"water_flow": 10000.0, "energy": 3500.0, "emission": 1050.0, "enabled": True},
    "细格栅": {"water_flow": 10000.0, "energy": 800.0, "emission": 240.0, "enabled": True},
    "曝气沉砂池": {"water_flow": 10000.0, "energy": 1200.0, "emission": 360.0, "enabled": True},
    "膜格栅": {"water_flow": 10000.0, "energy": 1000.0, "emission": 300.0, "enabled": True},
    "厌氧池": {"water_flow": 10000.0, "energy": 3000.0, "TN_in": 40.0, "TN_out": 30.0, "COD_in": 200.0, "COD_out": 180.0, "emission": 1200.0, "enabled": True},
    "缺氧池": {"water_flow": 10000.0, "energy": 3500.0, "TN_in": 30.0, "TN_out": 20.0, "COD_in": 180.0, "COD_out": 100.0, "emission": 1500.0, "enabled": True},
    "好氧池": {"water_flow": 10000.0, "energy": 5000.0, "TN_in": 20.0, "TN_out": 15.0, "COD_in": 100.0, "COD_out": 50.0, "emission": 1800.0, "enabled": True},
    "MBR膜池": {"water_flow": 10000.0, "energy": 4000.0, "emission": 1200.0, "enabled": True},
    "污泥处理车间": {"water_flow": 500.0, "energy": 2000.0, "PAM": 100.0, "emission": 800.0, "enabled": True},
    "DF系统": {"water_flow": 10000.0, "energy": 2500.0, "PAC": 300.0, "emission": 1000.0, "enabled": True},
    "催化氧化": {"water_flow": 10000.0, "energy": 1800.0, "emission": 700.0, "enabled": True},
    "鼓风机房": {"water_flow": 0.0, "energy": 2500.0, "emission": 900.0, "enabled": True},
    "消毒接触池": {"water_flow": 10000.0, "energy": 1000.0, "emission": 400.0, "enabled": True},
    "除臭系统": {"water_flow": 0.0, "energy": 1800.0, "emission": 600.0, "enabled": True},
}


def frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    if not records:
        return pd.DataFrame()
    return pd.DataFrame(records)


def clean(value: Any) -> Any:
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        return clean(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is pd.NA:
        return None
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return clean(df.to_dict(orient="records"))


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "tensorflow_available": False, "lstm_enabled": forecast.enabled(),
        "coze_configured": bool(os.getenv("COZE_AGENT_TOKEN") and os.getenv("COZE_PROJECT_ID")),
    }


@app.post("/api/data/upload")
async def upload_data(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(400, "仅支持 .xlsx 文件")
    data = await file.read()
    try:
        df, daily, info = detect_and_convert_data(io.BytesIO(data))
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"columns": list(df.columns), "rows": len(df), "is_daily_data": daily, "conversion_info": info, "records": records(df)}


@app.post("/api/data/simulate")
def simulate_data() -> dict[str, Any]:
    simulator = DataSimulator()
    out = simulator.generate_simulated_data(str(storage.DATA / "simulated_data.csv"))
    monthly_path = storage.DATA / "simulated_data_monthly.csv"
    monthly = pd.read_csv(monthly_path) if monthly_path.exists() else pd.DataFrame()
    return {"records": records(out), "monthly_records": records(monthly), "columns": list(out.columns)}


@app.get("/api/units")
def get_units() -> dict[str, Any]:
    return {"units": clean(UNITS)}


@app.put("/api/units/{name}")
def update_unit(name: str, payload: UnitUpdate):
    if name not in UNITS:
        raise HTTPException(404, "工艺单元不存在")
    UNITS[name].update({k: v for k, v in payload.model_dump().items() if v is not None})
    return {"name": name, "unit": clean(UNITS[name])}


def calc_chain(df: pd.DataFrame) -> pd.DataFrame:
    out = calculator.calculate_direct_emissions(df.copy())
    out = calculator.calculate_indirect_emissions(out)
    return calculator.calculate_unit_emissions(out)


@app.post("/api/carbon/direct")
def carbon_direct(payload: RecordsRequest):
    try:
        return {"records": records(calculator.calculate_direct_emissions(frame(payload.records))),
                "method": "legacy-cod-demo", "reportable": False,
                "warning": "旧版 COD 情景，仅供演示。IPCC 年度估算请用 methane-inventory。"}
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/carbon/indirect")
def carbon_indirect(payload: RecordsRequest):
    try:
        return {"records": records(calculator.calculate_indirect_emissions(frame(payload.records)))}
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/carbon/unit")
def carbon_unit(payload: RecordsRequest):
    try:
        return {"records": records(calc_chain(frame(payload.records)))}
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/carbon/metrics")
def carbon_metrics(payload: MetricsRequest):
    try:
        return clean(calculator.calculate_carbon_reduction_metrics(calc_chain(frame(payload.records)), payload.tech_applied))
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/optimization/run")
def optimization_run(payload: OptimizationRequest):
    try:
        return clean(calculator.optimize_parameters(frame(payload.records), payload.target_reduction))
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/optimization/scenario")
def optimization_scenario(payload: ScenarioRequest):
    try:
        engine = OptimizationEngine(calculator)
        scenario = {
            "电耗(kWh)": payload.scenario.get("aeration_adjust", 0) / 100,
            "PAC投加量(kg)": payload.scenario.get("pac_adjust", 0) / 100,
            "PAM投加量(kg)": payload.scenario.get("pam_adjust", 0) / 100,
            "次氯酸钠投加量(kg)": payload.scenario.get("naclo_adjust", 0) / 100,
            **{key: value for key, value in payload.scenario.items() if "(kWh)" in key or "(kg)" in key},
        }
        return clean(engine.simulate_scenario(frame(payload.records), scenario))
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/prediction/load")
def prediction_load():
    return {"loaded": False, "tensorflow_available": False, **forecast.worker("load")}


@app.post("/api/prediction/train")
def prediction_train(payload: RecordsRequest):
    try:
        data = records(calc_chain(frame(payload.records)))
        return {"trained": False, "tensorflow_available": False, **forecast.worker("train", data)}
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/prediction/predict")
def prediction_predict(payload: PredictionRequest):
    df = frame(payload.records)
    if df.empty:
        raise HTTPException(422, "请先上传运行数据")
    try:
        history_df = calc_chain(df.copy())
        history_df = history_df.sort_values("日期")
        output = forecast.worker("predict", records(history_df), payload.months)
        predicted = output.get("records")
        if predicted:
            mode = "legacy_model"
            notice = "旧版模型流程，可能包含内部估算，未完成独立验证"
        else:
            mode = "fallback"
            notice = output.get("message", "") + "。按末日总排放持平外推，仅供基准比较，无置信区间"
            predicted = records(forecast.baseline(history_df, payload.months * 30))
        history_records = records(history_df[["日期", "total_CO2eq"]]) if "日期" in history_df else []
        dates = [item.get("日期") for item in predicted if item.get("日期")]
        history_dates = [item.get("日期") for item in history_records if item.get("日期")]
        return {
            "mode": mode, "message": notice, "records": predicted, "history_records": history_records,
            "prediction_range": {"start": dates[0] if dates else None, "end": dates[-1] if dates else None},
            "history_range": {"start": history_dates[0] if history_dates else None, "end": history_dates[-1] if history_dates else None},
        }
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/technology/compare")
def technology_compare(payload: TechnologyRequest):
    try:
        out = calculator.compare_carbon_techs(payload.tech_list, frame(payload.records) if payload.records else None, payload.water_flow)
        return {"records": records(out)}
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/factors")
def factors(factor_type: str | None = None, region: str = "中国", date_value: str | None = None):
    if factor_type:
        return {"factor_type": factor_type, "region": region, "factor_value": factor_db.get_factor(factor_type, region, date_value)}
    target = ROOT / "work" / "factors.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    out = factor_db.export_factors(str(target), format="csv")
    return {"records": records(out), "fallback_mode": bool(getattr(factor_db, "is_fallback", False))}


@app.get("/api/factors/history")
def factor_history(factor_type: str = "电力", region: str = "中国"):
    return {"records": records(factor_db.get_factor_history(factor_type, region))}


@app.post("/api/factors")
def factor_update(payload: FactorUpdate):
    factor_db.update_factor(**payload.model_dump())
    return {"updated": True, "factor_value": factor_db.get_factor(payload.factor_type, payload.region, payload.effective_date)}


@app.get("/api/factors/export")
def factor_export(format: Literal["csv", "excel"] = "csv"):
    target = ROOT / "work" / ("carbon_factors.xlsx" if format == "excel" else "carbon_factors.csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    df = factor_db.export_factors(str(target), format=format)
    media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if format == "excel" else "text/csv"
    return StreamingResponse(iter([target.read_bytes()]), media_type=media, headers={"Content-Disposition": f'attachment; filename="{target.name}"'})


chat_history: list[dict[str, str]] = []


@app.get("/api/chat/history")
def get_chat_history():
    return {"messages": chat_history}


@app.delete("/api/chat/history")
def clear_chat_history():
    chat_history.clear()
    return {"cleared": True}


@app.post("/api/chat")
def chat(payload: dict[str, str]):
    message = payload.get("message", "")
    if not message.strip():
        return {"success": False, "response": "请输入问题。", "error": "empty_message"}
    if not (os.getenv("COZE_AGENT_TOKEN") and os.getenv("COZE_PROJECT_ID")):
        return {"success": False, "response": "智能体服务尚未配置，请在本地环境变量中配置", "error": "coze_configuration"}
    if CozeAPI is None:
        return {"success": False, "response": "数字人助手暂时不可用，请检查文件配置", "error": "coze_unavailable"}
    try:
        client = CozeAPI()
        result = client.chat(message, conversation_id=payload.get("conversation_id"))
    except Exception as exc:
        return {"success": False, "response": str(exc), "error": "coze_configuration"}
    chat_history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": result.get("response", "")}])
    return result


game_state = {"current_level": 0, "completed_levels": [], "error_counts": {}}


@app.get("/api/game/state")
def game_state_get():
    current = game_state["current_level"]
    level = GAME_LEVELS[current] if GAME_LEVELS else {}
    highest_unlocked = min(max(game_state["completed_levels"], default=-1) + 1, max(len(GAME_LEVELS) - 1, 0))
    levels = [{
        "id": index + 1, "name": item["name"],
        "completed": index in game_state["completed_levels"],
        "current": index == current,
        "unlocked": index <= highest_unlocked,
    } for index, item in enumerate(GAME_LEVELS)]
    return {
        **game_state, "level": clean(level), "levels": levels,
        "score": len(game_state["completed_levels"]) * 100,
        "progress": round(len(game_state["completed_levels"]) / max(len(GAME_LEVELS), 1) * 100),
        "highest_unlocked": highest_unlocked,
    }


@app.post("/api/game/submit")
def game_submit(payload: dict[str, Any]):
    idx = int(payload.get("level", game_state["current_level"]))
    order = payload.get("order", [])
    if idx != game_state["current_level"] or idx < 0 or idx >= len(GAME_LEVELS):
        raise HTTPException(400, "只能提交当前已解锁关卡")
    correct = [x["name"] for x in GAME_LEVELS[idx]["correct"]]
    if len(order) != len(correct):
        return {"correct": False, "message": "还没有完成全部步骤，请继续添加工艺模块", "state": game_state_get()}
    mismatch = next((index for index, name in enumerate(order) if index >= len(correct) or name != correct[index]), None)
    if mismatch is not None:
        key = f"{idx}_{mismatch}"
        count = game_state["error_counts"].get(key, 0) + 1
        game_state["error_counts"][key] = count
        correct_name = correct[mismatch]
        tips = GAME_LEVELS[idx].get("tips", {}).get(correct_name, ["再想想这个步骤的作用", "再想想它的功能特点", f"正确答案：{correct_name}"])
        tip = tips[min(count - 1, 2)]
        return {"correct": False, "message": f"第{mismatch + 1}步有问题：{tip}", "hint_level": min(count, 3), "state": game_state_get()}
    if idx not in game_state["completed_levels"]:
        game_state["completed_levels"].append(idx)
        game_state["completed_levels"].sort()
    return {"correct": True, "message": "恭喜！完全正确！本关已通过！", "score": 100, "state": game_state_get()}


@app.post("/api/game/reset")
def game_reset():
    game_state.update({"current_level": 0, "completed_levels": [], "error_counts": {}})
    return game_state_get()


@app.post("/api/game/next")
def game_next():
    current = game_state["current_level"]
    if current not in game_state["completed_levels"]:
        raise HTTPException(409, "请先通过当前关卡再解锁下一关")
    if current < len(GAME_LEVELS) - 1:
        game_state["current_level"] += 1
    else:
        game_state.update({"current_level": 0, "completed_levels": [], "error_counts": {}})
    return game_state_get()


@app.post("/api/game/previous")
def game_previous():
    if game_state["current_level"] > 0:
        game_state["current_level"] -= 1
    return game_state_get()


@app.post("/api/game/level")
def game_level(payload: dict[str, int]):
    index = int(payload.get("level", -1))
    state = game_state_get()
    if index < 0 or index >= len(GAME_LEVELS) or index > state["highest_unlocked"]:
        raise HTTPException(409, "该关卡尚未解锁")
    game_state["current_level"] = index
    return game_state_get()


@app.post("/api/game/undo")
def game_undo():
    return {"undone": True, "state": game_state_get()}


# Virtual Plant V1. Routes are intentionally thin: all state transitions live
# in app.simulation.SimulationEngine rather than API handlers.
@app.get("/api/virtual-plant/config", response_model=PlantConfig)
def virtual_plant_config():
    return virtual_plant.config


@app.get("/api/virtual-plant/state", response_model=PlantState)
def virtual_plant_state():
    return virtual_plant.current_state()


@app.get("/api/virtual-plant/history/{unit_id}", response_model=list[HistoryPoint])
def virtual_plant_history(unit_id: str, limit: int = 240):
    try:
        return virtual_plant.history(unit_id, min(max(limit, 1), 1000))
    except KeyError:
        raise HTTPException(404, "工艺单元不存在")


@app.get("/api/virtual-plant/units/{unit_id}", response_model=UnitDetailResponse)
def virtual_plant_unit(unit_id: str):
    try:
        return virtual_plant.unit_detail(unit_id)
    except KeyError:
        raise HTTPException(404, "工艺单元不存在")


@app.get("/api/virtual-plant/alarms", response_model=list[SimulationAlarmState])
def virtual_plant_alarms():
    return virtual_plant.current_state().alarms


@app.get("/api/virtual-plant/scenarios", response_model=list[ScenarioDefinition])
def virtual_plant_scenarios():
    return virtual_plant.scenarios


@app.get("/api/virtual-plant/formulas", response_model=list[FormulaRecord])
def virtual_plant_formulas():
    return virtual_plant.formulas


@app.post("/api/virtual-plant/start", response_model=SimulationActionResponse)
def virtual_plant_start():
    return {"success": True, "state": virtual_plant.start()}


@app.post("/api/virtual-plant/pause", response_model=SimulationActionResponse)
def virtual_plant_pause():
    return {"success": True, "state": virtual_plant.pause()}


@app.post("/api/virtual-plant/step", response_model=SimulationActionResponse)
def virtual_plant_step(payload: StepRequest):
    return {"success": True, "state": virtual_plant.step(payload.steps)}


@app.post("/api/virtual-plant/reset", response_model=SimulationActionResponse)
def virtual_plant_reset():
    return {"success": True, "state": virtual_plant.reset()}


@app.post("/api/virtual-plant/speed", response_model=SimulationActionResponse)
def virtual_plant_speed(payload: SpeedRequest):
    return {"success": True, "state": virtual_plant.set_speed(payload.speed)}


@app.post("/api/virtual-plant/scenario", response_model=SimulationActionResponse)
def virtual_plant_scenario(payload: SimulationScenarioRequest):
    try:
        return {"success": True, "state": virtual_plant.load_scenario(payload.scenario_id)}
    except KeyError:
        raise HTTPException(404, "仿真场景不存在")
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.patch("/api/virtual-plant/units/{unit_id}", response_model=SimulationActionResponse)
def virtual_plant_process_unit(unit_id: str, payload: ProcessUnitUpdateRequest):
    try:
        return {"success": True, "state": virtual_plant.update_process_unit(unit_id, payload)}
    except KeyError:
        raise HTTPException(404, "工艺单元不存在")
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.patch("/api/virtual-plant/units/{unit_id}/equipment/{equipment_id}", response_model=SimulationActionResponse)
def virtual_plant_equipment(unit_id: str, equipment_id: str, payload: EquipmentUpdateRequest):
    try:
        return {"success": True, "state": virtual_plant.update_equipment(unit_id, equipment_id, payload)}
    except KeyError:
        raise HTTPException(404, "工艺单元或设备不存在")
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/virtual-plant/snapshots", response_model=SnapshotResponse)
def virtual_plant_snapshot(payload: SnapshotRequest):
    try:
        return {"success": True, "snapshot_id": virtual_plant.save_snapshot(payload.name)}
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.post("/api/virtual-plant/snapshots/restore", response_model=SimulationActionResponse)
def virtual_plant_snapshot_restore(payload: SnapshotRestoreRequest):
    try:
        return {"success": True, "state": virtual_plant.restore_snapshot(payload.snapshot_id)}
    except KeyError:
        raise HTTPException(404, "状态快照不存在")
    except ValueError as exc:
        raise HTTPException(422, str(exc))


from .extended import create_extended_router

app.include_router(create_extended_router(calculator, factor_db, CozeAPI, chat_history, clean, frame, records))
