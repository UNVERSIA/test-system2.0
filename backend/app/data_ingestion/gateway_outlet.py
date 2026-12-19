"""Read-only single-outlet estimate and retrospective synchronization audit."""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import gas
from .schemas import NormalizedRecord


class Outlet(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    location: str = Field(min_length=1, max_length=96)
    tags: list[str] = Field(min_length=4, max_length=4)
    confirmed_dry_absolute: StrictBool = False
    shadow_cadence_s: int | None = Field(default=None, ge=10, le=86400, strict=True)


def validate_outlets(outlets, points):
    used, locations = set(), set()
    for outlet in outlets:
        if not set(outlet.tags) <= points.keys() or used.intersection(outlet.tags):
            raise ValueError("Unknown or reused outlet tag")
        if outlet.shadow_cadence_s and not outlet.confirmed_dry_absolute:
            raise ValueError("Shadow trial requires a confirmed outlet")
        group = [points[t] for t in outlet.tags]
        if {p.metric for p in group} != set(gas.FIELDS) or len({p.unit_id for p in group}) != 1:
            raise ValueError("One point per required gas metric in a single unit")
        address = (group[0].unit_id, outlet.location)
        if address in locations:
            raise ValueError("Duplicate outlet")
        used.update(outlet.tags)
        locations.add(address)


def evaluate_frame(outlet, points, frame):
    issues, rows, delays = [], [], {}
    for tag in outlet.tags:
        point = points[tag]
        if tag not in frame:
            issues.append(tag + " 缺报")
            continue
        row = frame[tag]
        stamp = datetime.fromisoformat(row["stamp"])
        if row["first_seen"] is None:
            issues.append(tag + " 首读时间未知")
        else:
            delays[tag] = (datetime.fromisoformat(row["first_seen"])-stamp).total_seconds()
        rows.append(NormalizedRecord(unit_id=point.unit_id, source_tag=tag, source_unit=point.unit,
            sensor_location=outlet.location, timestamp=stamp, standard_tag=point.metric,
            unit=row["unit"], value=row["value"], source_row=0, quality_code=row["quality"]))
    delay = max(delays.values()) if len(delays) == 4 else None
    if delay is not None and (min(delays.values()) < 0 or
            delay > min(points[t].max_age_s for t in outlet.tags)):
        issues.append("四项到齐时已有读数超时或时间异常")
    values = {}
    if len(rows) == 4:
        errors, values = gas.check(rows, outlet.location)
        issues.extend(errors)
    if not outlet.confirmed_dry_absolute:
        issues.append("台账未确认同一密闭出口、干基工况和绝压")
    return dict(issues=issues, delay_s=delay, sources={t:dict(r) for t,r in frame.items()},
                last_tags=[t for t in delays if delays[t] == delay],
                kg_ch4_h=None if issues else gas.mass_rate(values))


def frame_history(db, revision, reg, outlet, checked, limit):
    points = {p.tag:p for p in reg.points}
    frames = {}
    for tag in outlet.tags:
        for row in db.execute("""SELECT tag,stamp,value,unit,quality,first_seen FROM readings
                WHERE revision=? AND tag=? AND (first_seen IS NULL OR first_seen<=?)
                ORDER BY stamp DESC LIMIT ?""", (revision, tag, checked.isoformat(), limit)):
            frames.setdefault(row["stamp"], {})[tag] = row
    return [dict(stamp=t, **evaluate_frame(outlet, points, frames[t]))
            for t in sorted(frames)[-limit:]]


def audit(db, revision, reg, outlet, snapshot, checked):
    history = frame_history(db, revision, reg, outlet, checked, 120)
    inputs = [p for p in snapshot if p["tag"] in outlet.tags]
    times = {p["timestamp"] for p in inputs}
    issues = [p["tag"] + " 当前读数不可用" for p in inputs if p["reason"] != "good"]
    if len(times) != 1:
        issues.append("当前四项采样时刻不一致")
    current = None
    if not issues:
        current = next((r for r in history if r["stamp"] in times), None)
        issues = current["issues"] if current else ["未找到对应缓存"]
    return dict(location=outlet.location, unit_id=inputs[0]["unit_id"],
                confirmed=outlet.confirmed_dry_absolute, formula=gas.VERSION,
                inputs=inputs, history=history, issues=issues,
                current=current if not issues else None)
