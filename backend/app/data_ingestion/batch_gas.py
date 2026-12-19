"""Retrospective, single-outlet dry gas accounting. Independent of the replay clock."""
from collections import Counter
from datetime import datetime, timezone
from itertools import permutations
from math import fsum

from pydantic import AwareDatetime, BaseModel, Field, StrictBool

from . import archive, gas, horizons
from .backtest import evaluate
from .schemas import NormalizedRecord
from .service import ingestion_service


class BatchQuery(BaseModel):
    import_id: str
    revision: str
    unit_id: str
    location: str
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    max_gap_seconds: int = Field(ge=1, le=86400, strict=True)
    cadence_seconds: int = Field(ge=1, le=86400, strict=True)
    confirmed_dry_absolute: StrictBool = False
    backtest: StrictBool = False


def load(import_id, revision):
    batch = archive.verified_manifest(import_id)
    if not revision or batch.revision != revision:
        raise ValueError("批次版本已变化，请刷新历史列表。旧批次需重新导入")
    rows = [NormalizedRecord.model_validate(item) for item in ingestion_service.normalized_records(import_id)]
    if not rows or len(rows) != batch.record_count:
        raise ValueError("记录数量与批次不符")
    return batch, rows


def options(import_id, revision):
    batch, rows = load(import_id, revision)
    outlets = Counter((row.unit_id, row.sensor_location or "") for row in rows
                      if row.standard_tag == "ch4_concentration")
    return {"start": batch.first_sample, "end": batch.last_sample,
            "outlets": [{"unit_id": key[0], "location": key[1], "count": count}
                        for key, count in sorted(outlets.items())]}


def explain_change(samples):
    """Average each input's marginal rate change over all 24 substitution orders."""
    pairs = ((left, right) for left, right in zip(samples, samples[1:])
             if right["included"] and right["interval_kg"] is not None)
    pair = max(pairs, key=lambda p: abs(p[1]["kg_ch4_h"] - p[0]["kg_ch4_h"]), default=None)
    if pair is None:
        return None
    left, right = pair
    contributions = {tag: [] for tag in gas.FIELDS}
    for order in permutations(gas.FIELDS):
        inputs = left["inputs"].copy()
        previous = left["kg_ch4_h"]
        for tag in order:
            inputs[tag] = right["inputs"][tag]
            rate = gas.mass_rate(inputs)
            contributions[tag].append(rate - previous)
            previous = rate
    return {"method": "mean-marginal-24-v1", "start": left["timestamp"], "end": right["timestamp"],
            "from_rate": left["kg_ch4_h"], "to_rate": right["kg_ch4_h"],
            "delta": right["kg_ch4_h"]-left["kg_ch4_h"],
            "drivers": [{"metric": tag, "name": gas.FIELDS[tag][0], "unit": gas.FIELDS[tag][1],
                         "before": left["inputs"][tag], "after": right["inputs"][tag],
                         "contribution": fsum(values)/len(values)}
                        for tag, values in contributions.items()]}


def calculate(rows, query: BatchQuery):
    start = query.start or min(row.timestamp for row in rows)
    end = query.end or max(row.timestamp for row in rows)
    if end < start:
        raise ValueError("结束时间不得早于开始时间")
    if not query.location.strip():
        raise ValueError("缺少出口编号，请先核对测点位置")
    if query.backtest and (not query.confirmed_dry_absolute or query.cadence_seconds > query.max_gap_seconds):
        raise ValueError("回测前须确认气体口径，且预测步长不能超过最大间隔")
    grouped = gas.groups(row for row in rows if row.unit_id == query.unit_id
                         and row.sensor_location == query.location and start <= row.timestamp <= end)
    if not grouped:
        raise ValueError("该出口在指定时段内没有气相记录")
    samples, reasons = [], Counter()
    previous_identity = None
    for (_, location, stamp), items in sorted(grouped.items()):
        errors, inputs = gas.check(items, location)
        identity = sorted(row.point_key for row in items)
        previous = samples[-1] if samples else None
        seconds = (stamp-previous["timestamp"]).total_seconds() if previous else 0.0
        rate = gas.mass_rate(inputs) if not errors and query.confirmed_dry_absolute else None
        excluded = None
        if previous:
            if errors or previous["issues"]:
                excluded = "端点数据不合格"
            elif identity != previous_identity:
                excluded = "测点组合改变"
            elif seconds > query.max_gap_seconds:
                excluded = "超过最大间隔"
        included = bool(previous and not excluded)
        mass = None
        if included and query.confirmed_dry_absolute:
            mass = (previous["kg_ch4_h"] + rate) * seconds / 7200
        if excluded:
            reasons[excluded] += seconds
        samples.append({"timestamp": stamp, "issues": errors, "inputs": inputs,
                        "kg_ch4_h": rate, "interval_kg": mass, "seconds": seconds,
                        "included": included, "excluded": excluded,
                        "sources": [{"row": row.source_row, "tag": row.standard_tag,
                                     "point": row.source_tag, "equipment": row.equipment_id,
                                     "quality": row.quality_code, "value": row.original_value,
                                     "unit": row.source_unit} for row in items]})
        if any(row.gateway_first_seen for row in items):
            arrivals = [row.gateway_first_seen for row in items]
            samples[-1]["ready_at"] = max(arrivals) if all(arrivals) else None
            for src, arrival in zip(samples[-1]["sources"], arrivals):
                src["first_seen"] = arrival
        previous_identity = identity
    duration = (end-start).total_seconds()
    uncovered = (samples[0]["timestamp"]-start).total_seconds() + (end-samples[-1]["timestamp"]).total_seconds()
    if uncovered:
        reasons["首尾未观测"] = uncovered
    covered = fsum(row["seconds"] for row in samples if row["included"])
    masses = [row["interval_kg"] for row in samples if row["interval_kg"] is not None]
    return {"start": start, "end": end, "duration_seconds": duration, "covered_seconds": covered,
            "change": explain_change(samples),
            "coverage": covered/duration if duration else None,
            "excluded_seconds": dict(reasons), "valid_points": sum(not row["issues"] for row in samples),
            "covered_kg_ch4": fsum(masses) if masses else None, "samples": samples,
            "outlook": horizons.outlook(samples,query.cadence_seconds,end) if query.backtest else None,
            "evaluation": evaluate(samples, query.cadence_seconds) if query.backtest else None}


def analyze(query: BatchQuery):
    batch, rows = load(query.import_id, query.revision)
    audit = ingestion_service.audit_report(query.import_id)
    if audit.import_id != batch.import_id:
        raise ValueError("审计与批次不符")
    return {**calculate(rows, query), "parameters": query.model_dump(), "site": batch.site,
            "generated_at": datetime.now(timezone.utc), "formula": gas.VERSION,
            "algorithm": "adjacent-trapezoids-v1", "source_sha256": batch.sha256,
            "checksums": batch.checksums, "source_classification": batch.source_classification,
            "quarantined_rows": audit.quarantined_rows, "grade": audit.grade,
            "scope": "仅计入同步有效时段的单出口干气甲烷总量估算，未扣背景，不能代表全厂净排放或现场验证结果"}
