from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from datetime import datetime
from statistics import median
from typing import Iterable

from .schemas import AlignmentReport, MethanePrerequisites, NormalizedRecord


def _seconds(value: datetime) -> float:
    return value.timestamp()


def align_methane_scada(records: Iterable[NormalizedRecord], max_difference_s: float = 90) -> AlignmentReport:
    methane = sorted((item for item in records if item.standard_tag in {"ch4_concentration", "methane"}), key=lambda item: item.timestamp)
    scada = sorted((item for item in records if item.standard_tag in {"gas_flow", "ventilation_flow", "flow", "temperature", "gas_temperature", "gas_pressure"}), key=lambda item: item.timestamp)
    by_unit: dict[str, list[NormalizedRecord]] = defaultdict(list)
    for item in scada:
        by_unit[item.unit_id].append(item)
    times = {unit: [_seconds(item.timestamp) for item in items] for unit, items in by_unit.items()}
    differences: list[float] = []
    signed: list[float] = []
    unmatched: list[dict] = []
    matched = 0
    for item in methane:
        candidates = by_unit.get(item.unit_id, [])
        if not candidates:
            unmatched.append({"timestamp": item.timestamp, "unit_id": item.unit_id, "reason": "无同单元SCADA记录"})
            continue
        unit_times = times[item.unit_id]
        target = _seconds(item.timestamp)
        position = bisect_left(unit_times, target)
        neighbors = [index for index in (position - 1, position) if 0 <= index < len(candidates)]
        nearest = min(neighbors, key=lambda index: abs(unit_times[index] - target))
        difference = unit_times[nearest] - target
        if abs(difference) <= max_difference_s:
            matched += 1
            differences.append(round(abs(difference), 3))
            signed.append(round(difference, 3))
        else:
            unmatched.append({"timestamp": item.timestamp, "unit_id": item.unit_id, "nearest_difference_s": round(abs(difference), 3)})
    median_signed = median(signed) if signed else None
    hint = "未发现可计算时钟偏移的匹配记录"
    if median_signed is not None:
        if abs(median_signed) >= max_difference_s * 0.5:
            hint = f"最近邻时间差中位数为 {median_signed:.1f}s，建议检查TDLAS与SCADA时钟偏移"
        else:
            hint = f"最近邻时间差中位数为 {median_signed:.1f}s；仅作时钟风险筛查，不自动改钟"
    return AlignmentReport(
        before_methane_records=len(methane),
        before_scada_records=len(scada),
        after_records=matched,
        matched_records=matched,
        unmatched_records=unmatched,
        alignment_success_rate=round(matched / len(methane), 4) if methane else 0,
        max_allowed_time_difference_s=max_difference_s,
        nearest_time_differences_s=differences,
        median_signed_time_difference_s=median_signed,
        clock_offset_hint=hint,
    )


def assess_methane_prerequisites(
    records: Iterable[NormalizedRecord],
    formula_reference: str | None = None,
    formula_status: str = "awaiting_source",
) -> MethanePrerequisites:
    tags = {item.standard_tag for item in records if item.value is not None}
    has_concentration = bool(tags & {"ch4_concentration", "methane"})
    required_flow = bool(tags & {"gas_flow", "ventilation_flow"})
    has_temperature = bool(tags & {"gas_temperature", "temperature"})
    has_pressure = "gas_pressure" in tags
    missing: list[str] = []
    if not has_concentration:
        missing.append("methane_concentration")
    if not required_flow:
        missing.append("gas_flow_or_ventilation_flow")
    if not has_temperature:
        missing.append("gas_temperature")
    if not has_pressure:
        missing.append("gas_pressure")
    data_complete = not missing
    reasons: list[str] = []
    if has_concentration and missing:
        reasons.append("仅有浓度或部分气象数据，只允许浓度监测、趋势与风险提示，禁止宣称质量排放量")
    source_verified = bool(formula_reference) and formula_status == "verified"
    if not source_verified:
        reasons.append("缺少带精确出处且状态为verified的质量排放公式；本轮不发明或启用排放公式")
    return MethanePrerequisites(
        data_complete=data_complete,
        calculation_allowed=data_complete and source_verified,
        missing_fields=missing,
        reasons=reasons,
        formula_reference=formula_reference,
        formula_status=formula_status,
    )
