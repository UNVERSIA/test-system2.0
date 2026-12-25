"""Read-only gateway snapshot collector. No plant connection or write API."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from statistics import median
import math
import os
import sqlite3
import threading
from contextlib import closing
from datetime import timedelta, datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..storage import DATA
from . import shadow, mqtt_log
from .gateway_outlet import Outlet, validate_outlets, audit
from .units import RULES, convert_value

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
    outlets: list[Outlet] = Field(default_factory=list, max_length=64)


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


def timed_sample(row):
    sample = dict(zip(("stamp", "value", "reason", "quality", "first_seen"), row))
    seen = sample["first_seen"]
    sample["delay_s"] = ((datetime.fromisoformat(seen) -
                          datetime.fromisoformat(sample["stamp"])).total_seconds() if seen else None)
    return sample


def timing_summary(history, max_age):
    delays = sorted(r["delay_s"] for r in history if r["delay_s"] is not None)
    return dict(known=len(delays), unknown=len(history)-len(delays),
                late=sum(d > max_age for d in delays),
                p95_s=delays[math.ceil(.95*len(delays))-1] if delays else None,
                maximum_s=max(delays, default=None))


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
    if any(r.get("delay_s") is None or not 0 <= r["delay_s"] <= point["max_age_s"]
           for r in window):
        return {"status": "timing"}
    stamps = [datetime.fromisoformat(r["stamp"]) for r in window]
    if any(not 0 < (b-a).total_seconds() <= point["max_age_s"]
           for a, b in zip(stamps, stamps[1:])):
        return {"status": "gap"}
    baseline = median(r["value"] for r in window[:-1])
    delta = point["value"]-baseline
    exceeded = abs(delta) > limit or math.isclose(abs(delta), limit, rel_tol=1e-12)
    return {"status": "review" if exceeded else "within", "baseline": baseline,
            "delta": delta, "from": window[0]["stamp"], "to": window[-2]["stamp"]}


def point_state(point, row, now):
    stamp, value, unit, quality, reason = row or (
        None, None, convert_value(point.metric, 1, point.unit)[1], "", "absent")
    age = (now-datetime.fromisoformat(stamp)).total_seconds() if stamp else None
    if age is not None and (age < 0 or age > point.max_age_s):
        reason, value = "stale", None
    return dict(timestamp=stamp, value=value, unit=unit, quality=quality, reason=reason,
                age_s=int(age) if age is not None else None, change_limit=point.change_limit, max_age_s=point.max_age_s)


def record_transitions(db, key, points, rows, now):
    """Evaluate all tags inside the readings transaction, including absent tags."""
    db.execute("""CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, revision TEXT, tag TEXT, checked TEXT,
        previous TEXT, state TEXT, evidence TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS event_tag ON events(revision,tag,id)")
    db.execute("CREATE INDEX IF NOT EXISTS event_revision ON events(revision,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS reviews (
        event_id INTEGER, action TEXT, author TEXT, note TEXT, created TEXT,
        PRIMARY KEY(event_id,action), FOREIGN KEY(event_id) REFERENCES events(id))""")
    changes = {}
    for tag, point in points.items():
        current = point_state(point, rows.get(tag), now)
        window = []
        if point.change_limit is not None:
            cursor = db.execute("""SELECT stamp, value, reason, quality, first_seen FROM readings
                WHERE revision=? AND tag=? ORDER BY stamp DESC LIMIT 6""", (key, tag))
            window = [timed_sample(r) for r in cursor][::-1]
            changes[tag] = methane_change(current, window)
        state = current["reason"]
        if changes.get(tag, {}).get("status") == "review":
            state = "review"
        prior = db.execute("""SELECT state FROM events WHERE revision=? AND tag=?
            ORDER BY id DESC LIMIT 1""", (key, tag)).fetchone()
        previous = prior[0] if prior else None
        if previous == state or (previous is None and state == "good"):
            continue
        evidence = dict(**current, change=changes.get(tag), samples=window if state == "review" else [])
        db.execute("""INSERT INTO events(revision,tag,checked,previous,state,evidence)
            VALUES(?,?,?,?,?,?)""", (key, tag, now.isoformat(), previous, state,
            json.dumps(evidence, ensure_ascii=False, allow_nan=False)))
    events = [dict(id=i, tag=t, checked=c, previous=p, state=s, evidence=json.loads(e))
              for i,t,c,p,s,e in db.execute("""SELECT id,tag,checked,previous,state,evidence
                FROM events WHERE revision=? ORDER BY id DESC LIMIT 50""", (key,))]
    return changes, events


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    event_id: int = Field(gt=0, le=2**63-1, strict=True)
    action: Literal["ack", "close"]
    note: str = Field(min_length=1, max_length=500)


class Collector:
    def __init__(self, folder: Path, database: Path, units: dict[str, str], site: str | None = None):
        self.site = site
        self.folder, self.database, self.units = folder, database, units
        self.lock = threading.Lock()
        self.error = "starting"
        self.checked = None
        self.register = None
        self.stop = threading.Event()
        self.shadow_ready = threading.Event()
        self.shadow_failed = False
        self.mqtt = None
        self.backlog = False

    def poll(self, now=None):
        self.backlog = False
        fixed_time = now
        now = now or datetime.now(timezone.utc)
        try:
            raw = read_file(self.folder / "register.json")
            reg = Register.model_validate_json(raw.decode("utf-8-sig"))
            if (not self.site and not reg.synthetic) or (self.site and self.site != reg.site):
                return self.fail("unauthorized", now)
            points = {p.tag: p for p in reg.points}
            if len(points) != len(reg.points) or any(p.unit_id not in self.units for p in reg.points):
                raise ValueError
            validate_outlets(reg.outlets, points)
            # Keep the pre-outlet revision for unmodified registers.
            exclude = {"outlets":{i:{"shadow_cadence_s"} for i,o in enumerate(reg.outlets)
                                  if o.shadow_cadence_s is None}} if reg.outlets else {"outlets"}
            serialized = reg.model_dump_json(exclude=exclude)
            key = hashlib.sha256(serialized.encode()).hexdigest()
        except (ValueError, OSError, OverflowError):
            return self.fail("register", now)
        try:
            buffered = (self.folder / "mqtt.json").is_file()
            if not buffered:
                content = read_file(self.folder / "latest.csv")
                now = fixed_time or datetime.now(timezone.utc)
                file_rows = parse_snapshot(content, points, now)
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
                if "first_seen" not in {r[1] for r in db.execute("PRAGMA table_info(readings)")}:
                    db.execute("ALTER TABLE readings ADD COLUMN first_seen TEXT")
                bound = {t for outlet in reg.outlets for t in outlet.tags}
                info = None
                online = True
                if buffered:
                    payloads, info, latest = mqtt_log.page(db, self.folder, hashlib.sha256(raw).hexdigest())
                    try:
                        current = read_file(self.folder / "latest.csv")
                    except OSError:
                        current = None
                    online = bool(current and current == latest and not info["remaining"])
                    if not payloads and online:
                        payloads = [current]
                    now = fixed_time or datetime.now(timezone.utc)
                else:
                    payloads = [content]
                for index, payload in enumerate(payloads):
                    rows = parse_snapshot(payload, points, now) if buffered else file_rows
                    for tag, row in rows.items():
                        args = (key, tag)
                        latest = db.execute("""SELECT stamp,value,unit,quality,reason FROM readings
                            WHERE revision=? AND tag=? ORDER BY stamp DESC LIMIT 1""", args).fetchone()
                        if latest == row:
                            continue
                        if latest and row[0] <= latest[0]:
                            raise ValueError("rollback or conflicting value")
                        db.execute("""INSERT INTO readings
                            (revision,tag,stamp,value,unit,quality,reason,first_seen)
                            VALUES(?,?,?,?,?,?,?,?)""", (*args, *row, now.isoformat()))
                        db.execute("""DELETE FROM readings WHERE revision=? AND tag=? AND stamp <
                            (SELECT stamp FROM readings WHERE revision=? AND tag=?
                             ORDER BY stamp DESC LIMIT 1 OFFSET ?)""", args + args + (2015 if tag in bound else 119,))
                    more = index+1 < len(payloads) or bool(info and info["remaining"])
                    shadow.settle(db,key,reg,now,rows,defer_missing=more)
                    changes, events = record_transitions(db, key, points, rows, now)
        except (csv.Error, OverflowError):
            return self.fail("format", now)
        except ValueError:
            return self.fail("conflict", now)
        except (OSError, sqlite3.Error):
            return self.fail("storage", now)
        with self.lock:
            self.mqtt = info
            self.backlog = bool(info and info["remaining"])
            if not online:
                self.checked = now
                self.error = "catchup" if self.backlog else "offline"
                return
            self.register, self.key, self.rows = reg, key, rows
            self.changes, self.events = changes, events
            self.checked, self.error = now, None
        if any(o.shadow_cadence_s for o in reg.outlets):
            self.shadow_ready.set()

    def fail(self, code, now):
        with self.lock:
            self.mqtt = None
            self.error, self.checked = code, now

    def review(self, entry, author):
        with self.lock:
            if self.error or not self.site or self.key != entry.revision:
                raise ValueError("网关不可用或台账已变化")
            if not 0 <= (datetime.now(timezone.utc)-self.checked).total_seconds() <= 15:
                raise ValueError("采集已超时")
            with closing(sqlite3.connect(self.database, timeout=2)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT state FROM events WHERE revision=? AND id=?",
                                 (self.key, entry.event_id)).fetchone()
                if not row or row[0] == "good":
                    raise ValueError("请选择当前台账的异常事件")
                actions = {r[0] for r in db.execute("SELECT action FROM reviews WHERE event_id=?",
                                                    (entry.event_id,))}
                if entry.action in actions or (entry.action == "close" and "ack" not in actions):
                    raise ValueError("处置进度已变化，请刷新后先签收再办结")
                created = datetime.now(timezone.utc).isoformat()
                db.execute("INSERT INTO reviews VALUES(?,?,?,?,?)",
                           (entry.event_id, entry.action, author, entry.note, created))
                return dict(event_id=entry.event_id, action=entry.action, author=author, created=created)

    def view(self, selected=None, now=None, *, pending=False, before=None):
        now = now or datetime.now(timezone.utc)
        with self.lock:
            result = dict(checked=self.checked, server_time=now, points=[], history=[])
            if self.mqtt and self.error in (None, "catchup", "offline"):
                result["mqtt"] = self.mqtt
            if self.error:
                return dict(result, status=self.error)
            if not 0 <= (now-self.checked).total_seconds() <= 15:
                return dict(result, status="offline")
            reg, key, rows = self.register, self.key, self.rows
            changes, result["events"] = self.changes, self.events
            checked = self.checked
        for p in reg.points:
            row = rows.get(p.tag)
            state = point_state(p, row, now)
            review = state["reason"] == "good" and changes.get(p.tag, {}).get("status") == "review"
            result["points"].append(dict(**p.model_dump(exclude={"unit", "change_limit", "max_age_s"}),
                source_unit=p.unit, area=self.units[p.unit_id], review=review, **state))
        if self.site:
            try:
                with closing(sqlite3.connect(self.database, timeout=2)) as db:
                    db.row_factory = sqlite3.Row
                    db.execute("BEGIN")
                    upper = result["events"][0]["id"] if result["events"] else 0
                    if before is not None:
                        upper = min(upper, before-1)
                    records = db.execute("""SELECT id,tag,checked,previous,state,evidence FROM events
                        WHERE revision=? AND id<=? AND (?=0 OR (state!='good' AND NOT EXISTS (
                          SELECT 1 FROM reviews WHERE reviews.event_id=events.id AND action='close')))
                        ORDER BY id DESC LIMIT 51""", (key, upper, int(pending))).fetchall()
                    result["more"] = len(records) > 50
                    events = []
                    for item in records[:50]:
                        event = dict(item)
                        event["evidence"] = json.loads(event["evidence"])
                        event["reviews"] = [dict(r) for r in db.execute(
                            "SELECT action,author,note,created FROM reviews WHERE event_id=? ORDER BY rowid",
                            (event["id"],))]
                        events.append(event)
                    result["events"] = events
            except sqlite3.Error:
                return dict(status="storage", points=[], history=[])
        current = next((p for p in result["points"] if p["tag"] == selected), None)
        if current:
            try:
                with closing(sqlite3.connect(self.database, timeout=2)) as db:
                    db.row_factory = sqlite3.Row
                    db.execute("BEGIN")
                    outlet = next((o for o in reg.outlets if selected in o.tags), None)
                    if outlet:
                        result["outlet"] = audit(db, key, reg, outlet, result["points"], checked)
                        if outlet.shadow_cadence_s:
                            result["outlet"]["shadow"] = dict(shadow.summary(db,key,reg,outlet),
                                window=shadow.window_status(result["outlet"]["history"],
                                    timedelta(seconds=outlet.shadow_cadence_s)),
                                failed=self.shadow_failed)
                    history = db.execute("""SELECT stamp,value,reason,quality,first_seen FROM readings
                        WHERE revision=? AND tag=? AND stamp<=? ORDER BY stamp DESC LIMIT 120""",
                        (key, selected, rows[selected][0] if selected in rows else now.isoformat()))
                    result["history"] = [timed_sample(r) for r in history][::-1]
                    result["timing"] = timing_summary(result["history"], current["max_age_s"])
                    result["change"] = methane_change(current, result["history"])
            except sqlite3.Error:
                return dict(result, status="storage", points=[])
        return dict(result, status="connected", site=reg.site, synthetic=reg.synthetic, revision=key)

    def run_shadow(self):
        while not self.stop.is_set():
            if not self.shadow_ready.wait(1):
                continue
            self.shadow_ready.clear()
            try:
                shadow.issue(self)
                self.shadow_failed = False
            except Exception:
                # A model failure must not interrupt the independent sampler.
                self.shadow_failed = True

    def run(self):
        while not self.stop.is_set():
            self.poll()
            self.stop.wait(0.05 if self.backlog else 5)


def configured(units, site=None):
    folder = os.getenv("WATER_GATEWAY_DIR")
    if not folder:
        return None
    return Collector(Path(folder), DATA / "processed/gateway/monitor.sqlite3",
                     {u.id: u.name for u in units}, site)
