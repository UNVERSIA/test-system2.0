from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable

import pandas as pd

from .schemas import ColumnMapping, NormalizedRecord, QuarantineRecord, TransformationRecord
from .timestamps import parse_timestamp
from .units import STATUS_TAGS, UnitConversionError, convert_value, expected_unit


UNIT_ALIASES = {
    "粗格栅": "coarse_screen", "提升泵房": "lift_station", "细格栅": "fine_screen",
    "曝气沉砂池": "grit_chamber", "膜格栅": "membrane_screen", "厌氧池": "anaerobic_tank",
    "缺氧池": "anoxic_tank", "好氧池": "aerobic_tank", "MBR膜池": "mbr_tank", "MBR": "mbr_tank",
    "鼓风机房": "blower_house", "鼓风机": "blower_house", "污泥处理车间": "sludge_workshop",
    "DF系统": "df_system", "催化氧化": "catalytic_oxidation", "消毒接触池": "disinfection",
    "出水区域": "effluent_area", "出水": "effluent_area", "除臭系统": "odor_system",
}
for _unit_id in list(UNIT_ALIASES.values()):
    UNIT_ALIASES[_unit_id.lower()] = _unit_id

METRIC_ALIASES = {
    "流量": "flow", "处理水量": "flow", "进水流量": "flow", "出水流量": "flow", "flow": "flow",
    "液位": "level", "level": "level", "溶解氧": "DO", "do": "DO", "orp": "ORP", "氧化还原电位": "ORP",
    "ph": "pH", "酸碱度": "pH", "温度": "temperature", "水温": "temperature", "temperature": "temperature",
    "cod": "COD", "化学需氧量": "COD", "氨氮": "NH3N", "nh3n": "NH3N", "nh3-n": "NH3N",
    "tn": "TN", "总氮": "TN", "tp": "TP", "总磷": "TP", "ss": "SS", "悬浮物": "SS",
    "甲烷": "methane", "溶解甲烷": "methane", "methane": "methane", "methane_mg_l": "methane",
    "甲烷浓度": "ch4_concentration", "ch4浓度": "ch4_concentration", "ch4_concentration": "ch4_concentration", "tdlas甲烷": "ch4_concentration",
    "气体流量": "gas_flow", "通风流量": "ventilation_flow", "gas_flow": "gas_flow", "ventilation_flow": "ventilation_flow",
    "气体温度": "gas_temperature", "gas_temperature": "gas_temperature", "压力": "gas_pressure", "气体压力": "gas_pressure", "gas_pressure": "gas_pressure",
    "风机状态": "blower_status", "鼓风机状态": "blower_status", "blower_status": "blower_status",
    "泵状态": "pump_status", "pump_status": "pump_status", "设备状态": "equipment_status", "equipment_status": "equipment_status",
    "风机频率": "blower_frequency", "鼓风机频率": "blower_frequency", "blower_frequency": "blower_frequency",
    "泵频率": "pump_frequency", "pump_frequency": "pump_frequency", "风机风量": "blower_airflow", "鼓风机风量": "blower_airflow", "风量": "blower_airflow", "blower_airflow": "blower_airflow",
    "风机功率": "blower_power", "鼓风机功率": "blower_power", "blower_power": "blower_power", "泵功率": "pump_power", "pump_power": "pump_power",
    "泵流量": "pump_flow", "pump_flow": "pump_flow", "回流量": "reflux_flow", "reflux_flow": "reflux_flow",
    "加药量": "dosing", "dosing": "dosing", "污泥排放量": "sludge_wasting", "排泥量": "sludge_wasting", "sludge_wasting": "sludge_wasting",
}

TIMESTAMP_ALIASES = {"timestamp", "time", "datetime", "日期时间", "时间戳", "时间", "日期"}
UNIT_COLUMN_ALIASES = {"unit_id", "process_unit", "工艺单元", "所属工艺单元", "单元"}
METRIC_COLUMN_ALIASES = {"standard_tag", "metric", "指标", "指标类型", "标准点位"}
VALUE_COLUMN_ALIASES = {"value", "数值", "测量值", "值"}
SOURCE_UNIT_ALIASES = {"unit", "单位", "原单位"}
QUALITY_ALIASES = {"quality_code", "quality", "质量码", "传感器质量码"}
SOURCE_TAG_ALIASES = {"source_tag", "原始点位", "点位", "测点"}
EQUIPMENT_ALIASES = {"equipment_id", "设备id", "设备编号"}
RECOMMENDED_FIELDS = [
    "flow", "level", "DO", "ORP", "pH", "temperature", "COD", "NH3N", "TN", "TP", "SS",
    "blower_status", "blower_frequency", "blower_airflow", "blower_power", "pump_status",
    "pump_frequency", "pump_flow", "pump_power", "reflux_flow", "dosing", "sludge_wasting",
    "ch4_concentration", "gas_flow", "gas_temperature", "gas_pressure", "quality_code",
]
DEFAULT_UNITS = {"flow": "coarse_screen", "DO": "aerobic_tank", "methane": "anaerobic_tank"}


def _clean(text: Any) -> str:
    return re.sub(r"\s+", "", str(text or "").strip()).lower()


def _unit_from_column(column: str) -> str | None:
    matches = re.findall(r"[\(（\[【]([^\)）\]】]+)[\)）\]】]", column)
    return matches[-1].strip() if matches else None


def infer_unit(unit: Any) -> str | None:
    cleaned = _clean(unit)
    for alias, unit_id in sorted(UNIT_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if cleaned == _clean(alias):
            return unit_id
    return None


def infer_metric(metric: Any) -> str | None:
    cleaned = _clean(metric)
    if cleaned in METRIC_ALIASES:
        return METRIC_ALIASES[cleaned]
    for alias, standard in sorted(METRIC_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if _clean(alias) and _clean(alias) in cleaned:
            return standard
    return None


def _special_tag(column: str) -> str | None:
    cleaned = _clean(column)
    if cleaned in UNIT_COLUMN_ALIASES:
        return "__unit__"
    if cleaned in METRIC_COLUMN_ALIASES:
        return "__metric__"
    if cleaned in VALUE_COLUMN_ALIASES:
        return "__value__"
    if cleaned in SOURCE_UNIT_ALIASES:
        return "__source_unit__"
    if cleaned in QUALITY_ALIASES:
        return "__quality__"
    if cleaned in SOURCE_TAG_ALIASES:
        return "__source_tag__"
    if cleaned in EQUIPMENT_ALIASES:
        return "__equipment__"
    if cleaned in {"sensor_location", "测点位置"}:
        return "__location__"
    if cleaned in {"indoor_outdoor", "室内/室外", "室内室外"}:
        return "__indoor_outdoor__"
    if cleaned in {"ventilation_condition", "罩体或通风条件", "通风条件"}:
        return "__ventilation__"
    return None


def suggest_mappings(columns: Iterable[str]) -> tuple[list[ColumnMapping], str | None, str]:
    columns = list(columns)
    timestamp = next((column for column in columns if _clean(column) in TIMESTAMP_ALIASES), None)
    specials = {column: _special_tag(column) for column in columns}
    layout = "long" if "__metric__" in specials.values() and "__value__" in specials.values() else "wide"
    mappings: list[ColumnMapping] = []
    for column in columns:
        if column == timestamp:
            mappings.append(ColumnMapping(source_column=column, standard_tag="__timestamp__", value_type="timestamp", confidence=1))
            continue
        special = specials[column]
        if special:
            value_type = "text"
            if special == "__value__":
                value_type = "numeric"
            mappings.append(ColumnMapping(source_column=column, standard_tag=special, value_type=value_type, confidence=1))
            continue
        source_unit = _unit_from_column(column)
        without_unit = re.sub(r"[\(（\[【][^\)）\]】]+[\)）\]】]", "", column).strip()
        parts = [part for part in re.split(r"[./|]", without_unit) if part]
        unit_id = None
        metric_text = without_unit
        if parts:
            possible = infer_unit(parts[0])
            if possible:
                unit_id = possible
                metric_text = ".".join(parts[1:])
        metric = infer_metric(metric_text)
        if metric:
            unit_id = unit_id or DEFAULT_UNITS.get(metric)
            value_type = "status" if metric in STATUS_TAGS else "numeric"
            mappings.append(ColumnMapping(source_column=column, standard_tag=metric, unit_id=unit_id, source_unit=source_unit, standard_unit=expected_unit(metric), value_type=value_type, confidence=0.95 if unit_id else 0.65))
        else:
            mappings.append(ColumnMapping(source_column=column, standard_tag="__ignore__", value_type="text", confidence=0))
    mapped = {item.standard_tag for item in mappings if item.standard_tag and not item.standard_tag.startswith("__")}
    if any(item.standard_tag == "__quality__" for item in mappings):
        mapped.add("quality_code")
    return mappings, timestamp, layout


def missing_fields(tags: Iterable[str]) -> list[str]:
    present = set(tags)
    return [tag for tag in RECOMMENDED_FIELDS if tag not in present]


@dataclass
class NormalizationResult:
    records: list[NormalizedRecord] = field(default_factory=list)
    quarantine: list[QuarantineRecord] = field(default_factory=list)
    transformations: list[TransformationRecord] = field(default_factory=list)
    unit_conflicts: list[dict] = field(default_factory=list)
    dimension_errors: list[dict] = field(default_factory=list)
    unmapped_units: list[dict] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    timestamp_attempts: int = 0
    timestamp_successes: int = 0


def _raw(row: pd.Series) -> dict[str, Any]:
    result = {}
    for key, value in row.items():
        if pd.isna(value):
            result[str(key)] = None
        elif hasattr(value, "item"):
            result[str(key)] = value.item()
        else:
            result[str(key)] = value
    return result


def _transformation_key(operation: str, method: str, reason: str, reversible: bool, quality: str) -> tuple:
    return operation, method, reason, reversible, quality


def normalize_records(frame: pd.DataFrame, mappings: list[ColumnMapping], timestamp_column: str, timezone: str, header_rows: int = 1) -> NormalizationResult:
    result = NormalizationResult()
    by_special = {item.standard_tag: item for item in mappings if item.standard_tag and item.standard_tag.startswith("__")}
    wide = [item for item in mappings if item.standard_tag and not item.standard_tag.startswith("__")]
    long_mode = "__metric__" in by_special and "__value__" in by_special
    transform_groups: dict[tuple, dict] = {}
    quality_column = by_special.get("__quality__")
    if quality_column:
        wide = [item for item in wide if item.source_column != quality_column.source_column]

    def transform(operation: str, original: Any, method: str, reason: str, reversible: bool, quality: str) -> None:
        key = _transformation_key(operation, method, reason, reversible, quality)
        group = transform_groups.setdefault(key, {"original_values": [], "affected_rows": 0})
        group["affected_rows"] += 1
        if len(group["original_values"]) < 100:
            group["original_values"].append(original)

    for index, row in frame.iterrows():
        source_row = int(index) + header_rows + 1 if isinstance(index, int) else len(result.records) + header_rows + 1
        raw = _raw(row)
        timestamp, error, naive = parse_timestamp(row.get(timestamp_column), timezone)
        result.timestamp_attempts += 1
        if error:
            result.quarantine.append(QuarantineRecord(source_row=source_row, reason=error, raw=raw))
            continue
        result.timestamp_successes += 1
        if naive:
            transform("timestamp_localization", row.get(timestamp_column), f"localize:{timezone}->UTC", "原始本地时间无偏移，按用户确认时区本地化；未自动校正时钟", True, "B")
        quality = str(row.get(quality_column.source_column, "UNKNOWN") or "UNKNOWN") if quality_column else "UNKNOWN"
        candidates: list[tuple[str, str | None, Any, Any, str | None, str | None, str | None]] = []
        if long_mode:
            metric_column = by_special["__metric__"].source_column
            value_column = by_special["__value__"].source_column
            unit_column = by_special.get("__unit__")
            source_unit_column = by_special.get("__source_unit__")
            source_tag_column = by_special.get("__source_tag__")
            metric_raw = row.get(metric_column) or (row.get(source_tag_column.source_column) if source_tag_column else None)
            tag = infer_metric(metric_raw)
            unit_id = infer_unit(row.get(unit_column.source_column)) if unit_column else None
            if not tag:
                result.quarantine.append(QuarantineRecord(source_row=source_row, reason=f"无法识别指标：{metric_raw!r}", raw=raw))
                continue
            if not unit_id:
                result.unmapped_units.append({"source_row": source_row, "value": row.get(unit_column.source_column) if unit_column else None})
                result.quarantine.append(QuarantineRecord(source_row=source_row, reason="测点与工艺单元无法对应", raw=raw))
                continue
            source_unit = row.get(source_unit_column.source_column) if source_unit_column else None
            equipment = by_special.get("__equipment__")
            point = row.get(source_tag_column.source_column) if source_tag_column else None
            candidates.append((tag, unit_id, row.get(value_column), source_unit, str(row.get(equipment.source_column)) if equipment and row.get(equipment.source_column) else None, "numeric" if tag not in STATUS_TAGS else "status", str(point).strip() if point is not None else None))
        else:
            for item in wide:
                if not item.unit_id:
                    result.unmapped_units.append({"source_row": source_row, "column": item.source_column})
                    result.quarantine.append(QuarantineRecord(source_row=source_row, reason=f"字段 {item.source_column} 未配置工艺单元", raw=raw))
                    continue
                candidates.append((item.standard_tag, item.unit_id, row.get(item.source_column), item.source_unit, item.equipment_id, item.value_type, item.source_column))
        for tag, unit_id, value, source_unit, equipment_id, value_type, source_tag in candidates:
            if value_type == "status" or tag in STATUS_TAGS:
                status = None if value is None or (isinstance(value, str) and not value.strip()) else str(value).strip().lower()
                result.records.append(NormalizedRecord(source_tag=source_tag, source_unit=str(source_unit).strip() if source_unit else None, timestamp=timestamp, unit_id=unit_id, standard_tag=tag, status_value=status, quality_code=quality, source_row=source_row, original_value=value, equipment_id=equipment_id))
                continue
            try:
                converted, standard_unit, method = convert_value(tag, value, source_unit)
            except UnitConversionError as exc:
                message = str(exc)
                conflict = {"source_row": source_row, "standard_tag": tag, "source_unit": source_unit, "error": message}
                if "单位" in message or "转换" in message:
                    result.unit_conflicts.append(conflict)
                    if "未登记" not in message:
                        result.dimension_errors.append(conflict)
                result.quarantine.append(QuarantineRecord(source_row=source_row, reason=message, raw=raw))
                continue
            metadata: dict[str, Any] = {}
            if long_mode:
                for special, field_name in (("__location__", "sensor_location"), ("__indoor_outdoor__", "indoor_outdoor"), ("__ventilation__", "ventilation_condition")):
                    column = by_special.get(special)
                    if column:
                        metadata[field_name] = str(row.get(column.source_column) or "") or None
            result.records.append(NormalizedRecord(source_tag=source_tag, source_unit=str(source_unit).strip() if source_unit else None, timestamp=timestamp, unit_id=unit_id, standard_tag=tag, value=converted, unit=standard_unit, quality_code=quality, source_row=source_row, original_value=value, equipment_id=equipment_id, **metadata))
            if converted is None:
                transform("missing_preservation", value, method, "缺失值保留为空，不补零、不默认插值", True, "C")
            elif method != "identity":
                transform("unit_conversion", {"value": value, "unit": source_unit, "converted": converted, "standard_unit": standard_unit}, method, "通过集中单位字典执行受控转换", True, "B")
    result.records.sort(key=lambda item: (item.timestamp, item.source_row, item.unit_id, item.standard_tag))
    present = {item.standard_tag for item in result.records}
    if quality_column:
        present.add("quality_code")
    result.missing_fields = missing_fields(present)
    for key, group in transform_groups.items():
        operation, method, reason, reversible, quality = key
        result.transformations.append(TransformationRecord(operation=operation, method=method, reason=reason, reversible=reversible, data_quality=quality, **group))
    return result
