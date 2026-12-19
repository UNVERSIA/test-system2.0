"""Engineering estimate for one metered dry gas outlet. See docs/GAS_RATE.md."""
from collections import defaultdict
from datetime import datetime
from math import isfinite

from pydantic import BaseModel, StrictBool

from .schemas import NormalizedRecord

FIELDS = {
    "ch4_concentration": ("气相甲烷", "%vol"),
    "gas_flow": ("工况气量", "m³/h"),
    "gas_temperature": ("气温", "°C"),
    "gas_pressure": ("绝压", "kPa"),
}
VERSION = "dry-outlet-ideal-v1"


class GasRequest(BaseModel):
    session_id: str
    timestamp: datetime
    unit_id: str
    location: str
    confirmed_dry_absolute: StrictBool = False


def groups(records):
    grouped = defaultdict(list)
    for row in records:
        if row.standard_tag in FIELDS:
            grouped[row.unit_id, row.sensor_location or "", row.timestamp].append(row)
    return grouped


def check(rows: list[NormalizedRecord], location: str):
    errors = []
    if not location.strip():
        errors.append("缺少出口标识，请在长表填写测点位置")
    values = {}
    for tag, (name, unit) in FIELDS.items():
        matches = [row for row in rows if row.standard_tag == tag]
        if len(matches) != 1:
            errors.append(name + ("有多条记录" if matches else "无同步记录"))
            continue
        row = matches[0]
        value = row.value
        if not row.source_unit or row.unit != unit:
            errors.append(f"{name}需显式单位并可转换为{unit}")
        elif row.quality_code.strip().upper() != "GOOD":
            errors.append(f"{name}质量码非 GOOD")
        elif value is None or not isfinite(value):
            errors.append(f"{name}缺测")
        elif not {
            "ch4_concentration": 0 <= value <= 100,
            "gas_flow": 0 <= value <= 1e7,
            "gas_temperature": -50 <= value <= 150,
            "gas_pressure": 0 < value <= 10000,
        }[tag]:
            errors.append(f"{name}超出工程筛查范围")
        else:
            values[tag] = value
    return errors, values


def mass_rate(values: dict[str, float]) -> float:
    """Dry outlet, absolute kPa and actual cubic metres per hour."""
    return (values["ch4_concentration"] / 100 * values["gas_flow"]
                * values["gas_pressure"] * 1000 * 0.0160425
                / (8.314462618 * (values["gas_temperature"] + 273.15)))


def preview(engine, query: GasRequest):
    if not engine or engine.session_id != query.session_id:
        raise ValueError("请重新打开上传回放")
    if query.timestamp.tzinfo is None or query.timestamp not in engine._by_timestamp:
        raise ValueError("回放时刻无效")
    if query.unit_id not in engine.units:
        raise ValueError("工艺单元无效")
    rows = groups(engine._by_timestamp[query.timestamp]).get(
        (query.unit_id, query.location, query.timestamp), [])
    errors, values = check(rows, query.location)
    rate = None
    if not errors and query.confirmed_dry_absolute:
        rate = mass_rate(values)
    return {
        **query.model_dump(), "import_id": engine.import_id, "formula": VERSION,
        "issues": errors, "inputs": values, "kg_ch4_h": rate,
        "sources": [row.model_dump(include={"source_row", "source_tag", "standard_tag",
                    "original_value", "source_unit", "value", "unit", "quality_code"}) for row in rows],
        "scope": "单出口干气甲烷总质量流率估算，未扣背景，不代表全厂净排放",
    }
