"""Read-only gateway snapshot collector. No plant connection or write API."""
from __future__ import annotations

import csv
import hashlib
import io
from statistics import median
import math
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .units import RULES, convert_value

ROOT = Path(__file__).resolve().parents[3]
COLUMNS = ["tag", "timestamp", "value", "unit", "quality"]


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tag: str = Field(min_length=1, max_length=96)
    name: str = Field(min_length=1, max_length=96)
    unit_id: str
    metric: str
    unit: str = Field(min_length=1, max_length=16)
    max_age_s: int = Field(ge=5, le=86400, strict=True)

    change_limit: float | None = Field(default=None, gt=0, allow_inf_nan=False, strict=True)

    @model_validator(mode="after")
    def check_units(self):
        if self.metric not in RULES:
            raise ValueError("unknown metric")
        if self.change_limit is not None and self.metric not in {"methane", "ch4_concentration"}:
            raise ValueError("change_limit requires a methane measurement")
        convert_value(self.metric, 1, self.unit)
        return self


class Register(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    site: str = Field(min_length=1, max_length=96)
    synthetic: bool = Field(strict=True)
    points: list[Point] = Field(min_length=1, max_length=256)


def read_file(path: Path) -> bytes:
    with path.open("rb") as f:
        content = f.read(1024 * 1024 + 1)
    if len(content) > 1024 * 1024:
        raise ValueError("size")
    return content


def parse_snapshot(content: bytes, points: dict[str, Point], now: datetime):
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, None) != COLUMNS:
        raise ValueError("header")
    result = {}
    for row in reader:
        tag, raw_time, raw, unit, quality = (v.strip() for v in row)
        if tag not in points or tag in result or len(quality) > 32:
            raise ValueError("unexpected tag, duplicate or quality")
        p = points[tag]
        stamp = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp > now:
            raise ValueError("ambiguous or future timestamp")
        stamp = stamp.astimezone(timezone.utc)
        value = None
        standard = convert_value(p.metric, 1, p.unit)[1]
        if unit != p.unit:
            reason = "unit"
        elif quality != "GOOD":
            reason = "quality"
        elif not raw:
            reason = "missing"
        else:
            try:
                value = convert_value(p.metric, raw, unit)[0]
                if value is None or not math.isfinite(value):
                    raise ValueError
                if p.metric in {"level", "ch4_concentration"} and not 0 <= value <= 100:
                    raise ValueError
                if p.metric in {"methane", "DO"} and value < 0:
                    raise ValueError
                reason = "good"
            except ValueError:
                value, reason = None, "invalid"
        result[tag] = (stamp.isoformat(), value, standard, quality, reason)
    if not result:
        raise ValueError("empty file")
    return result


def methane_change(point, history):
    """Compare the current good methane sample against five prior observations."""
    limit = point["change_limit"]
    if limit is None:
        return None
    window = history[-6:]
    if (point["reason"] != "good" or len(window) < 6
            or window[-1]["stamp"] != point["timestamp"]
            or any(r["reason"] != "good" for r in window)):
        return {"status": "insufficient"}
    stamps = [datetime.fromisoformat(r["stamp"]) for r in window]
    if any(not 0 < (b-a).total_seconds() <= point["max_age_s"]
           for a, b in zip(stamps, stamps[1:])):
        return {"status": "gap"}
    baseline = median(r["value"] for r in window[:-1])
    delta = point["value"]-baseline
    exceeded = abs(delta) > limit or math.isclose(abs(delta), limit, rel_tol=1e-12)
    return {"status": "review" if exceeded else "within", "baseline": baseline,
            "delta": delta, "from": window[0]["stamp"], "to": window[-2]["stamp"]}


class Collector:
    def __init__(self, folder: Path, database: Path, units: dict[str, str]):
        self.folder, self.database, self.units = folder, database, units
        self.lock = threading.Lock()
        self.error = "starting"
        self.checked = None
        self.register = None
        self.stop = threading.Event()

    def poll(self, now=None):
        now = now or datetime.now(timezone.utc)
        try:
            reg = Register.model_validate_json(read_file(self.folder / "register.json").decode("utf-8-sig"))
            points = {p.tag: p for p in reg.points}
            if len(points) != len(reg.points) or any(p.unit_id not in self.units for p in reg.points):
                raise ValueError
            key = hashlib.sha256(reg.model_dump_json().encode()).hexdigest()
        except (ValueError, OSError, OverflowError):
            return self.fail("register", now)
        try:
            rows = parse_snapshot(read_file(self.folder / "latest.csv"), points, now)
        except OSError:
            return self.fail("offline", now)
        except (ValueError, csv.Error, OverflowError):
            return self.fail("format", now)
        try:
            self.database.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.database, timeout=2)) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS readings (
                  revision TEXT, tag TEXT, stamp TEXT, value REAL, unit TEXT,
                  quality TEXT, reason TEXT, PRIMARY KEY(revision, tag, stamp))""")
                db.execute("BEGIN IMMEDIATE")
                for tag, row in rows.items():
                    args = (key, tag)
                    latest = db.execute("""SELECT stamp,value,unit,quality,reason FROM readings
                        WHERE revision=? AND tag=? ORDER BY stamp DESC LIMIT 1""", args).fetchone()
                    if latest == row:
                        continue
                    if latest and row[0] <= latest[0]:
                        raise ValueError("rollback or conflicting value")
                    db.execute("INSERT INTO readings VALUES(?,?,?,?,?,?,?)", (*args, *row))
                    db.execute("""DELETE FROM readings WHERE revision=? AND tag=? AND stamp <
                        (SELECT stamp FROM readings WHERE revision=? AND tag=?
                         ORDER BY stamp DESC LIMIT 1 OFFSET 119)""", args + args)
        except ValueError:
            return self.fail("conflict", now)
        except (OSError, sqlite3.Error):
            return self.fail("storage", now)
        with self.lock:
            self.register, self.key, self.rows = reg, key, rows
            self.checked, self.error = now, None

    def fail(self, code, now):
        with self.lock:
            self.error, self.checked = code, now

    def view(self, selected=None, now=None):
        now = now or datetime.now(timezone.utc)
        with self.lock:
            result = dict(checked=self.checked, server_time=now, points=[], history=[])
            if self.error:
                return dict(result, status=self.error)
            if not 0 <= (now-self.checked).total_seconds() <= 15:
                return dict(result, status="offline")
            reg, key, rows = self.register, self.key, self.rows
        for p in reg.points:
            row = rows.get(p.tag)
            stamp, value, unit, quality, reason = row or (None, None, convert_value(p.metric, 1, p.unit)[1], "", "absent")
            age = (now-datetime.fromisoformat(stamp)).total_seconds() if stamp else None
            if age is not None and (age < 0 or age > p.max_age_s):
                reason, value = "stale", None
            result["points"].append(dict(**p.model_dump(exclude={"unit"}), source_unit=p.unit,
                area=self.units[p.unit_id], timestamp=stamp, value=value, unit=unit, quality=quality,
                age_s=int(age) if age is not None else None, reason=reason))
        current = next((p for p in result["points"] if p["tag"] == selected), None)
        if current:
            try:
                with closing(sqlite3.connect(self.database, timeout=2)) as db:
                    db.row_factory = sqlite3.Row
                    history = db.execute("""SELECT stamp,value,quality,reason FROM readings
                        WHERE revision=? AND tag=? ORDER BY stamp DESC LIMIT 120""", (key, selected))
                    result["history"] = list(reversed([dict(r) for r in history]))
                    result["change"] = methane_change(current, result["history"])
            except sqlite3.Error:
                return dict(result, status="storage", points=[])
        return dict(result, status="connected", site=reg.site, synthetic=reg.synthetic, revision=key)

    def run(self):
        while not self.stop.is_set():
            self.poll()
            self.stop.wait(5)


def configured(units):
    folder = os.getenv("WATER_GATEWAY_DIR")
    if not folder:
        return None
    return Collector(Path(folder), ROOT / "data/processed/gateway/monitor.sqlite3",
                     {u.id: u.name for u in units})
