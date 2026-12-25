"""Prospective one-step forecasts. No controls, alarms or retrospective issuance."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from statistics import mean

from . import backtest, gas, shadow_coverage
from .gateway_outlet import evaluate_frame, frame_history


def utcnow():
    return datetime.now(timezone.utc)


def read_frame(db, key, target, outlet):
    rows = db.execute("""SELECT tag,stamp,value,unit,quality,first_seen FROM readings
        WHERE revision=? AND stamp=? AND tag IN (?,?,?,?)""", (key,target,*outlet.tags))
    return {r[0]:dict(zip(("tag","stamp","value","unit","quality","first_seen"), r)) for r in rows}


def retain_unissued(db, key, enabled, points, snapshot, now):
    """Keep valid on-grid observations even when no forecast was made."""
    db.execute("""CREATE TABLE IF NOT EXISTS shadow_unissued (
        revision TEXT, outlet TEXT, target TEXT, checked TEXT, formula TEXT,
        kg_ch4_h REAL NOT NULL, sources TEXT NOT NULL,
        PRIMARY KEY(revision,outlet,target))""")
    for group, outlet in enabled.items():
        row = db.execute("SELECT anchor FROM shadow_schedule WHERE revision=? AND outlet=?",
                         (key,group)).fetchone()
        if not row:
            continue
        anchor = datetime.fromisoformat(row[0])
        step = timedelta(seconds=outlet.shadow_cadence_s)
        # Revisit a timestamp as each of the four instruments arrives.
        for stamp in {snapshot[tag][0] for tag in outlet.tags if tag in snapshot}:
            target = datetime.fromisoformat(stamp)
            if target <= anchor or target > now or (target-anchor) % step:
                continue
            args = (key, group, stamp)
            if db.execute("""SELECT 1 FROM shadow_trials WHERE revision=? AND outlet=? AND target=?
                    UNION ALL SELECT 1 FROM shadow_unissued WHERE revision=? AND outlet=? AND target=?""",
                    args + args).fetchone():
                continue
            frame = read_frame(db,key,stamp,outlet)
            if len(frame) != 4:
                continue
            result = evaluate_frame(outlet, points, frame)
            if not result["issues"]:
                db.execute("INSERT INTO shadow_unissued VALUES(?,?,?,?,?,?,?)",
                           (*args,now.isoformat(),gas.VERSION,result["kg_ch4_h"],
                            json.dumps(result["sources"],allow_nan=False)))


def settle(db, key, reg, now, snapshot, *, defer_missing=False):
    """Resolve only previously committed forecasts during a later successful poll."""
    enabled = {o.tags[0]:o for o in reg.outlets if o.shadow_cadence_s}
    if not enabled:
        return
    db.execute("""CREATE TABLE IF NOT EXISTS shadow_trials (
        revision TEXT, outlet TEXT, target TEXT, issued TEXT, forecast TEXT,
        status TEXT NOT NULL DEFAULT 'pending', result TEXT,
        PRIMARY KEY(revision,outlet,target))""")
    db.execute("""CREATE INDEX IF NOT EXISTS shadow_waiting ON shadow_trials(revision,target)
                  WHERE status='pending'""")
    points = {p.tag:p for p in reg.points}
    due = db.execute("""SELECT outlet,target,issued FROM shadow_trials WHERE revision=?
                        AND status='pending' AND target<=?""", (key,now.isoformat())).fetchall()
    resolved = []
    for group, target, issued in due:
        outlet = enabled[group]
        frame = read_frame(db,key,target,outlet)
        deadline = datetime.fromisoformat(target)+timedelta(seconds=min(points[t].max_age_s for t in outlet.tags))
        if len(frame)<4 and (defer_missing or now<=deadline):
            continue
        result = evaluate_frame(outlet, points, frame)
        if any(r["first_seen"] and r["first_seen"]<=issued for r in frame.values()):
            result["issues"].append("首读时间未晚于预测")
            result["kg_ch4_h"] = None
        status = "missing" if len(frame)<4 else "invalid" if result["issues"] else "scored"
        resolved.append((group,datetime.fromisoformat(target),status))
        result["checked"] = now.isoformat()
        db.execute("""UPDATE shadow_trials SET status=?, result=? WHERE revision=? AND
            outlet=? AND target=? AND status='pending'""",
            (status,json.dumps(result,allow_nan=False),key,group,target))
    shadow_coverage.advance(db,key,enabled,now,snapshot,resolved)
    retain_unissued(db,key,enabled,points,snapshot,now)


def adaptive_slope(train, x, length):
    """Fit a bounded one-step trend by least absolute error on this continuous run."""
    from statistics import median

    # For nonzero slopes, |dy - w*s| = |s| * |dy/s - w|.
    # The weighted median minimizes this objective. Restrict w to [0,1].
    n = min(48, max(0, length-4))
    pairs = []
    for _, features, actual in train[len(train)-n:]:
        slope = median(features[1:4])
        if slope:
            pairs.append(((actual-features[0])/slope, abs(slope)))
    weight = 0.
    if len(pairs) >= 8:
        half = sum(scale for _, scale in pairs)/2
        for ratio, scale in sorted(pairs):
            half -= scale
            if half <= 0:
                weight = min(1., max(0., ratio))
                break
    delta = median(x[1:4])
    return dict(version="adaptive-slope-v1", samples=n, informative=len(pairs),
                weight=weight, delta=delta, estimate=max(0., x[0]+weight*delta))


def window_status(frames, step):
    """Describe only the input window, independently of whether a trial was issued."""
    count = 0
    expected = None
    reason = "warmup"
    for frame in reversed(frames[-4:]):
        stamp = datetime.fromisoformat(frame["stamp"])
        if expected is not None and stamp != expected:
            reason = "gap"
            break
        if frame["issues"]:
            reason = "invalid_input"
            break
        count += 1
        expected = stamp-step
    return dict(samples=count, required=4, reason="complete" if count==4 else reason)


def forecast(frames, reg, step):
    if window_status(frames, step)["reason"] != "complete":
        return None
    metrics = {p.tag:p.metric for p in reg.points}
    window, train = [], []
    level, length = 0., 0
    for frame in frames:
        stamp = datetime.fromisoformat(frame["stamp"])
        if window and stamp-window[-1]["timestamp"] != step:
            window.clear()
        if frame["issues"]:
            window.clear()
            continue
        rate = frame["kg_ch4_h"]
        if not window:
            level, length = rate, 1
        else:
            level, length = .3*rate + .7*level, length+1
        if len(window)==4:
            train.append((stamp,backtest.features(window),frame["kg_ch4_h"]))
            window.pop(0)
        window.append(dict(timestamp=stamp,kg_ch4_h=frame["kg_ch4_h"],
            inputs={metrics[t]:v["value"] for t,v in frame["sources"].items()}))
    x = backtest.features(window)
    estimates = {"persistence":x[0], "rolling_mean":x[4]}
    if len(train)>=30:
        estimates = {k:v[0] for k,v in backtest.predict(train, [(stamp+step,x,None)]).items()}
    return dict(protocol="outlet-shadow-v1", formula=gas.VERSION, origin=frames[-1]["stamp"],
        slope=adaptive_slope(train,x,length),
        comparison=dict(version="trend-v1", alpha=.3, samples=length, ses=level,
                        source="residual_forest" if "residual_forest" in estimates else "persistence"),
        train_count=len(train), seed=backtest.SEED, estimates=estimates,
        inputs=[dict(stamp=f["stamp"],rate=f["kg_ch4_h"],delay_s=f["delay_s"]) for f in frames[-4:]])


def issue(collector, clock=utcnow):
    with collector.lock:
        if collector.error:
            return
        reg, key, checked, rows = collector.register, collector.key, collector.checked, collector.rows
    ages = {p.tag:p.max_age_s for p in reg.points}
    for outlet in reg.outlets:
        if not outlet.shadow_cadence_s or collector.stop.is_set():
            continue
        stamps = {rows[t][0] if t in rows else None for t in outlet.tags}
        if len(stamps)!=1 or None in stamps:
            continue
        stamp = stamps.pop()
        origin = datetime.fromisoformat(stamp)
        step = timedelta(seconds=outlet.shadow_cadence_s)
        target = origin+step
        group = outlet.tags[0]
        if clock()>=target:
            continue
        with closing(sqlite3.connect(collector.database,timeout=2)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            args = (key, group, target.isoformat())
            if db.execute("SELECT 1 FROM shadow_trials WHERE revision=? AND outlet=? AND target=?", args).fetchone():
                continue
            frames = frame_history(db,key,reg,outlet,checked,512)
            db.commit()
            if not frames or frames[-1]["stamp"]!=stamp:
                continue
            result = forecast(frames,reg,step)
            if not result:
                continue
            payload = json.dumps(result,allow_nan=False)
            with collector.lock:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("""SELECT 1 FROM readings WHERE revision=? AND tag IN (?,?,?,?)
                                AND stamp>? LIMIT 1""",(key,*outlet.tags,stamp)).fetchone():
                    continue
                issued = clock()
                if (collector.error or key!=collector.key or collector.stop.is_set()
                    or not 0 <= (issued-collector.checked).total_seconds() <= 15
                    or issued<checked or issued>=target
                    or (issued-origin).total_seconds()>min(ages[t] for t in outlet.tags)
                    or any(collector.rows.get(t)!=rows[t] for t in outlet.tags)):
                    continue
                db.execute("""INSERT OR IGNORE INTO shadow_trials
                    (revision,outlet,target,issued,forecast) VALUES(?,?,?,?,?)""",
                    (*args,issued.isoformat(),payload))


def summary(db,key,reg,outlet):
    rows = db.execute("""SELECT target,issued,forecast,status,result FROM shadow_trials
        WHERE revision=? AND outlet=? ORDER BY target DESC LIMIT 100""",(key,outlet.tags[0]))
    trials = [dict(target=t,issued=i,lead_s=(datetime.fromisoformat(t)-datetime.fromisoformat(i)).total_seconds(),
              **json.loads(f),status=s,result=json.loads(r) if r else None) for t,i,f,s,r in rows]
    scored = [r for r in trials if r["status"]=="scored"]
    paired = [r for r in scored if "residual_forest" in r["estimates"]]
    mae = {k:mean(abs(r["result"]["kg_ch4_h"]-r["estimates"][k]) for r in paired)
           for k in paired[0]["estimates"]} if paired else {}
    return dict(cadence_s=outlet.shadow_cadence_s,trials=trials,scored=len(scored),
                paired=len(paired),paired_mae=mae,coverage=shadow_coverage.report(db,key,reg,outlet))
