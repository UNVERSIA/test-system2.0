from __future__ import annotations

import html
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median
from typing import Any

from .alignment import align_methane_scada, assess_methane_prerequisites
from .mapping import NormalizationResult
from .schemas import AuditIssue, NormalizedRecord, QualityReport


RANGES: dict[str, tuple[float, float]] = {
    "flow": (0, 1_000_000), "level": (0, 100), "DO": (0, 30), "ORP": (-2000, 2000),
    "pH": (0, 14), "temperature": (-20, 80), "gas_temperature": (-50, 150),
    "COD": (0, 100_000), "NH3N": (0, 10_000), "TN": (0, 20_000), "TP": (0, 5_000), "SS": (0, 200_000),
    "methane": (0, 100), "ch4_concentration": (0, 100), "gas_flow": (0, 10_000_000),
    "ventilation_flow": (0, 10_000_000), "gas_pressure": (0, 10_000), "blower_frequency": (0, 100),
    "pump_frequency": (0, 100), "blower_power": (0, 100_000), "pump_power": (0, 100_000),
}
LAB_TAGS = {"COD", "NH3N", "TN", "TP", "SS"}
SCADA_TAGS = {"flow", "level", "DO", "ORP", "pH", "temperature", "blower_status", "blower_frequency", "blower_power"}


def _issue(code: str, severity: str, message: str, count: int, rows: list[int] | None = None, timestamps: list[datetime] | None = None, details: dict | None = None) -> AuditIssue:
    return AuditIssue(code=code, severity=severity, message=message, count=count, rows=(rows or [])[:100], timestamps=(timestamps or [])[:100], details=details or {})


def _groups(records: list[NormalizedRecord]) -> dict[tuple[str, ...], list[NormalizedRecord]]:
    grouped: dict[tuple[str, ...], list[NormalizedRecord]] = defaultdict(list)
    for record in records:
        grouped[record.point_key].append(record)
    for items in grouped.values():
        items.sort(key=lambda item: (item.timestamp, item.source_row))
    return grouped


def audit_quality(
    normalization: NormalizationResult,
    import_id: str,
    max_alignment_seconds: float = 90,
    formula_reference: str | None = None,
    formula_status: str = "awaiting_source",
) -> QualityReport:
    records = normalization.records
    issues: list[AuditIssue] = []
    attempts = normalization.timestamp_attempts
    successes = normalization.timestamp_successes
    parse_rate = successes / attempts if attempts else 0
    timestamp_failures = [item for item in normalization.quarantine if "时间" in item.reason]
    if timestamp_failures:
        issues.append(_issue("TIMESTAMP_PARSE", "critical", "部分时间戳无法解析，相关行已隔离", len(timestamp_failures), [item.source_row for item in timestamp_failures]))

    seen: set[tuple] = set()
    duplicate_rows: list[int] = []
    duplicate_times: list[datetime] = []
    for record in records:
        key = (record.timestamp, *record.point_key)
        if key in seen:
            duplicate_rows.append(record.source_row)
            duplicate_times.append(record.timestamp)
        seen.add(key)
    if duplicate_rows:
        issues.append(_issue("DUPLICATE_TIMESTAMP", "warning", "同一测点和时间戳存在重复记录；回放采用最后一条且保留审计", len(duplicate_rows), duplicate_rows, duplicate_times))

    ordered_by_source = sorted(records, key=lambda item: item.source_row)
    out_of_order = 0
    previous_by_unit: dict[tuple[str, ...], datetime] = {}
    out_of_order_rows: list[int] = []
    for record in ordered_by_source:
        key = record.point_key
        previous = previous_by_unit.get(key)
        if previous and record.timestamp < previous:
            out_of_order += 1
            out_of_order_rows.append(record.source_row)
        previous_by_unit[key] = record.timestamp
    if out_of_order:
        issues.append(_issue("OUT_OF_ORDER", "warning", "源文件存在时间倒序；标准化仅排序并保留源行号", out_of_order, out_of_order_rows))

    interval_counter: Counter[int] = Counter()
    intervals_by_kind: dict[str, list[float]] = {"SCADA": [], "LAB": []}
    for (unit_id, tag, *point), items in _groups(records).items():
        unique_times = sorted({item.timestamp for item in items})
        for first, second in zip(unique_times, unique_times[1:]):
            seconds = int((second - first).total_seconds())
            interval_counter[seconds] += 1
            kind = "LAB" if tag in LAB_TAGS else "SCADA" if tag in SCADA_TAGS else "OTHER"
            if kind in intervals_by_kind:
                intervals_by_kind[kind].append(seconds)
    if interval_counter:
        issues.append(_issue("SAMPLING_INTERVALS", "info", "采样间隔已统计，不据此推造更高频数据", sum(interval_counter.values()), details={"seconds": dict(interval_counter)}))
    if intervals_by_kind["SCADA"] and intervals_by_kind["LAB"]:
        scada_median = median(intervals_by_kind["SCADA"])
        lab_median = median(intervals_by_kind["LAB"])
        if max(scada_median, lab_median) / max(min(scada_median, lab_median), 1) >= 10:
            issues.append(_issue("SCADA_LAB_FREQUENCY", "warning", "SCADA与化验采样频率差异显著，禁止把低频化验直接伪造成分钟级动态", 1, details={"scada_median_s": scada_median, "lab_median_s": lab_median}))

    numeric = [item for item in records if item.status_value is None]
    missing = [item for item in numeric if item.value is None]
    missing_rate = len(missing) / len(numeric) if numeric else 0
    if missing:
        issues.append(_issue("MISSING_VALUES", "warning", "缺失值保留为空，不补零、不默认插值", len(missing), [item.source_row for item in missing], [item.timestamp for item in missing]))
    continuous_missing: list[dict[str, Any]] = []
    for (unit_id, tag, *point), items in _groups(records).items():
        run: list[NormalizedRecord] = []
        for item in [*items, None]:
            if item is not None and item.value is None and item.status_value is None:
                run.append(item)
            else:
                if run:
                    continuous_missing.append({"unit_id": unit_id, "standard_tag": tag, "point": point, "start": run[0].timestamp, "end": run[-1].timestamp, "records": len(run)})
                run = []
    if continuous_missing:
        issues.append(_issue("CONTINUOUS_MISSING", "warning", "发现连续缺失时段，回放显示无记录", len(continuous_missing), details={"period_count": len(continuous_missing)}))

    constants: list[dict[str, Any]] = []
    for (unit_id, tag, *point), items in _groups(records).items():
        run: list[NormalizedRecord] = []
        for item in [*items, None]:
            if item is not None and item.value is not None and (not run or item.value == run[-1].value):
                run.append(item)
            else:
                if len(run) >= 4:
                    constants.append({"unit_id": unit_id, "standard_tag": tag, "point": point, "value": run[-1].value, "start": run[0].timestamp, "end": run[-1].timestamp, "records": len(run)})
                run = [item] if item is not None and item.value is not None else []
    if constants:
        issues.append(_issue("CONSTANT_SEGMENT", "warning", "发现异常常数段，保留原值并提示核查传感器", len(constants), details={"segments": constants[:20]}))

    out_of_range: list[NormalizedRecord] = []
    spikes: list[NormalizedRecord] = []
    for (unit_id, tag, *point), items in _groups(records).items():
        bounds = RANGES.get(tag)
        values = [item.value for item in items if item.value is not None]
        deltas = [abs(second - first) for first, second in zip(values, values[1:])]
        typical_delta = median(deltas) if deltas else 0
        span = bounds[1] - bounds[0] if bounds else max(values, default=1)
        previous: NormalizedRecord | None = None
        for item in items:
            if item.value is None:
                continue
            if bounds and not bounds[0] <= item.value <= bounds[1]:
                out_of_range.append(item)
            if previous and previous.value is not None:
                threshold = max(typical_delta * 5, span * 0.2, 1e-9)
                if abs(item.value - previous.value) > threshold:
                    spikes.append(item)
            previous = item
    if out_of_range:
        issues.append(_issue("OUT_OF_RANGE", "critical", "越界值仅标记，不直接删除；请核查量程和仪表", len(out_of_range), [item.source_row for item in out_of_range], [item.timestamp for item in out_of_range]))
    if spikes:
        issues.append(_issue("SPIKE", "warning", "发现相对历史步长显著的突变值，保留原值供复核", len(spikes), [item.source_row for item in spikes], [item.timestamp for item in spikes]))

    quality_counts = Counter(item.quality_code or "UNKNOWN" for item in records)
    bad_quality = sum(count for code, count in quality_counts.items() if code.upper() not in {"GOOD", "OK", "GOOD_QUALITY", "0", "192"})
    if quality_counts:
        issues.append(_issue("QUALITY_CODES", "warning" if bad_quality else "info", "质量码分布已记录；坏质量值不自动删除", sum(quality_counts.values()), details={"distribution": dict(quality_counts), "non_good_records": bad_quality}))
    if normalization.unit_conflicts:
        issues.append(_issue("UNIT_CONFLICT", "critical", "发现单位冲突或量纲错误，相关行已隔离", len(normalization.unit_conflicts), details={"items": normalization.unit_conflicts[:50]}))
    if normalization.unmapped_units:
        issues.append(_issue("UNMAPPED_UNIT", "critical", "测点与工艺单元无法对应，相关行已隔离", len(normalization.unmapped_units), details={"items": normalization.unmapped_units[:50]}))
    if normalization.missing_fields:
        issues.append(_issue("MISSING_FIELDS", "info", "文件未提供的指标已列出，不以DEMO值补齐", len(normalization.missing_fields), details={"fields": normalization.missing_fields}))
    if any(item.operation == "timestamp_localization" for item in normalization.transformations):
        issues.append(_issue("TIMEZONE_CONFIRMATION", "info", "本地时间已按用户确认时区转换UTC；未自动推断或修复时钟", attempts, details={"timezone_risk": "offset-free source timestamps"}))

    methane_alignment = None
    if any(item.standard_tag in {"methane", "ch4_concentration"} for item in records):
        methane_alignment = align_methane_scada(records, max_alignment_seconds)
        if any(item.standard_tag == "ch4_concentration" for item in records) and not any(item.standard_tag in {"gas_flow", "ventilation_flow"} for item in records):
            issues.append(_issue("METHANE_FLOW_UNSYNCHRONIZED", "warning", "存在甲烷浓度但无同步气体/通风流量，禁止质量排放计算", 1))
        elif methane_alignment.unmatched_records:
            issues.append(_issue("METHANE_ALIGNMENT", "warning", "部分甲烷记录未在最大允许时间差内匹配SCADA", len(methane_alignment.unmatched_records), details={"clock_hint": methane_alignment.clock_offset_hint}))

    prerequisites = assess_methane_prerequisites(records, formula_reference, formula_status)
    anomaly_times = sorted({item.timestamp for item in [*out_of_range, *spikes, *missing] if item is not None} | {item.timestamp for item in records if item.quality_code.upper() in {"BAD", "INVALID", "FAULT"} or (item.standard_tag == "methane" and item.value is not None and item.value >= 2)})
    if not records:
        grade = "D"
    elif parse_rate < 0.8 or len(normalization.quarantine) > max(attempts * 0.2, 1):
        grade = "D"
    elif normalization.quarantine or missing_rate > 0.2 or out_of_range:
        grade = "C"
    elif missing or bad_quality or duplicate_rows or constants or spikes:
        grade = "B"
    else:
        grade = "A"
    return QualityReport(
        import_id=import_id,
        generated_at=datetime.now(timezone.utc),
        grade=grade,
        total_source_rows=attempts,
        normalized_records=len(records),
        quarantined_rows=len(normalization.quarantine),
        timestamp_parse_rate=round(parse_rate, 4),
        duplicate_timestamps=len(duplicate_rows),
        out_of_order_timestamps=out_of_order,
        sampling_interval_seconds={str(key): value for key, value in sorted(interval_counter.items())},
        missing_rate=round(missing_rate, 4),
        continuous_missing_periods=continuous_missing,
        constant_segments=constants,
        out_of_range_values=len(out_of_range),
        spike_values=len(spikes),
        quality_code_distribution=dict(quality_counts),
        unit_conflicts=normalization.unit_conflicts,
        dimension_errors=normalization.dimension_errors,
        unmapped_units=normalization.unmapped_units,
        missing_fields=normalization.missing_fields,
        issues=issues,
        transformations=normalization.transformations,
        methane_alignment=methane_alignment,
        methane_prerequisites=prerequisites,
        replay_anomaly_timestamps=anomaly_times,
    )


def report_markdown(report: QualityReport) -> str:
    lines = [
        "# V2.1 数据质量审计报告", "", f"- 导入ID：`{report.import_id}`", f"- 生成时间：{report.generated_at.isoformat()}",
        f"- 数据质量等级：**{report.grade}**", f"- 源数据行：{report.total_source_rows}", f"- 标准化记录：{report.normalized_records}",
        f"- 隔离行：{report.quarantined_rows}", f"- 时间戳解析率：{report.timestamp_parse_rate:.2%}", f"- 缺失率：{report.missing_rate:.2%}",
        f"- 重复时间戳：{report.duplicate_timestamps}", f"- 时间倒序：{report.out_of_order_timestamps}", "",
        "> 本报告不将模拟数据标记为真实数据；不默认补零、不删除异常值、不默认线性插值。", "", "## 问题清单", "",
        "| 级别 | 规则 | 数量 | 说明 |", "|---|---|---:|---|",
    ]
    for issue in report.issues:
        lines.append(f"| {issue.severity} | {issue.code} | {issue.count} | {issue.message} |")
    lines.extend(["", "## 缺失字段", "", "、".join(f"`{field}`" for field in report.missing_fields) or "无", "", "## 甲烷计算前置条件", ""])
    lines.append(f"- 必要数据完整：{'是' if report.methane_prerequisites.data_complete else '否'}")
    lines.append(f"- 允许质量排放计算：{'是' if report.methane_prerequisites.calculation_allowed else '否'}")
    lines.extend(f"- {reason}" for reason in report.methane_prerequisites.reasons)
    if report.methane_alignment:
        alignment = report.methane_alignment
        lines.extend(["", "## TDLAS / SCADA 对齐", "", f"- 对齐成功率：{alignment.alignment_success_rate:.2%}", f"- 最大允许时间差：{alignment.max_allowed_time_difference_s:.0f}s", f"- 对齐前后记录数：{alignment.before_methane_records} → {alignment.after_records}", f"- 未匹配：{len(alignment.unmatched_records)}", f"- 时钟提示：{alignment.clock_offset_hint}"])
    lines.extend(["", "## 转换与处理记录", "", "| 操作 | 方法 | 行数 | 可逆 | 质量等级 |", "|---|---|---:|---|---|"])
    for item in report.transformations:
        lines.append(f"| {item.operation} | {item.method} | {item.affected_rows} | {'是' if item.reversible else '否'} | {item.data_quality} |")
    return "\n".join(lines) + "\n"


def report_html(report: QualityReport) -> str:
    markdown = report_markdown(report)
    rows = "".join(f"<tr><td>{html.escape(issue.severity)}</td><td>{html.escape(issue.code)}</td><td>{issue.count}</td><td>{html.escape(issue.message)}</td></tr>" for issue in report.issues)
    return f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>数据质量审计 {html.escape(report.import_id)}</title><style>body{{font:16px/1.6 'Microsoft YaHei',sans-serif;background:#0b171d;color:#dce9ec;max-width:1100px;margin:32px auto;padding:0 24px}}table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #29404a;padding:10px;text-align:left}}.grade{{font-size:32px;color:#62d6bd}}pre{{white-space:pre-wrap;background:#10232b;padding:16px;overflow:auto}}</style></head><body><h1>V2.1 数据质量审计</h1><p>导入ID：{html.escape(report.import_id)}</p><p class='grade'>质量等级 {report.grade}</p><table><thead><tr><th>级别</th><th>规则</th><th>数量</th><th>说明</th></tr></thead><tbody>{rows}</tbody></table><h2>完整报告</h2><pre>{html.escape(markdown)}</pre></body></html>"""
