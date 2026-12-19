"""Fixed-cadence observation windows for prospective outlet predictions."""
from datetime import datetime, timedelta
import json

from .gateway_outlet import frame_history


def advance(db, key, enabled, now, rows, resolved):
    """Advance in the same transaction as settlement. Do not expand outage gaps."""
    db.execute("""CREATE TABLE IF NOT EXISTS shadow_schedule (
        revision TEXT, outlet TEXT, anchor TEXT, started TEXT, checked TEXT,
        issued INTEGER DEFAULT 0, forest INTEGER DEFAULT 0, off_grid INTEGER DEFAULT 0,
        scored INTEGER DEFAULT 0, invalid INTEGER DEFAULT 0, missing INTEGER DEFAULT 0,
        PRIMARY KEY(revision,outlet))""")
    for group, outlet in enabled.items():
        step = timedelta(seconds=outlet.shadow_cadence_s)
        args = (key, group)
        state = db.execute("SELECT anchor,checked FROM shadow_schedule WHERE revision=? AND outlet=?",args).fetchone()
        if not state:
            # Start prospectively even if only one instrument is reporting.
            stamps = [datetime.fromisoformat(rows[t][0]) for t in outlet.tags if t in rows]
            if not stamps or not timedelta(0) <= now-max(stamps) < step:
                continue
            db.execute("""INSERT INTO shadow_schedule(revision,outlet,anchor,started,checked)
                          VALUES (?,?,?,?,?)""", (*args,max(stamps).isoformat(),now.isoformat(),now.isoformat()))
            continue
        anchor, checked = map(datetime.fromisoformat, state)
        if now < checked:
            raise ValueError("shadow clock rollback")
        issued = forest = off_grid = 0
        for target, payload in db.execute("""SELECT target,forecast FROM shadow_trials
                WHERE revision=? AND outlet=? AND target>? AND target<=?""",
                (*args,checked.isoformat(),now.isoformat())):
            if (datetime.fromisoformat(target)-anchor) % step:
                off_grid += 1
                continue
            issued += 1
            forest += int("residual_forest" in json.loads(payload)["estimates"])
        settled = [status for tag,t,status in resolved if tag==group and t>anchor and not (t-anchor)%step]
        db.execute("""UPDATE shadow_schedule SET checked=?,issued=issued+?,forest=forest+?,
            off_grid=off_grid+?,scored=scored+?,invalid=invalid+?,missing=missing+?
            WHERE revision=? AND outlet=?""",
            (now.isoformat(),issued,forest,off_grid,settled.count("scored"),settled.count("invalid"),
             settled.count("missing"),*args))


def report(db, key, reg, outlet):
    args = (key,outlet.tags[0])
    row = db.execute("SELECT * FROM shadow_schedule WHERE revision=? AND outlet=?",args).fetchone()
    if not row:
        return None
    anchor, checked = map(datetime.fromisoformat,(row["anchor"],row["checked"]))
    step = timedelta(seconds=outlet.shadow_cadence_s)
    due = (checked-anchor)//step
    issued = row["issued"]
    pending = issued-sum(row[k] for k in ("scored","invalid","missing"))
    result = {k:row[k] for k in ("anchor","started","checked","issued","forest","off_grid","scored","invalid","missing")}
    result.update(protocol="fixed-grid-v1",due=due,unissued=due-issued,pending=pending,
                  first_target=(anchor+step).isoformat(),recent=[])
    if not due:
        return result
    first = max(1,due-99)
    targets = [(anchor+i*step).isoformat() for i in range(first,due+1)]
    placeholders = ",".join("?" for _ in targets)
    records = {t:(status,issued_at) for t,status,issued_at in db.execute(
        f"""SELECT target,status,issued FROM shadow_trials WHERE revision=? AND outlet=?
            AND target IN ({placeholders})""",(*args,*targets))}
    # Availability evidence only. Never infer a process failure from a missing forecast.
    history = frame_history(db,key,reg,outlet,checked,512) if len(records)<len(targets) else []
    frames = {f["stamp"]:f for f in history}
    for target in reversed(targets):
        if target in records:
            status, issued_at = records[target]
            result["recent"].append(dict(target=target,status=status,issued=issued_at))
            continue
        end = datetime.fromisoformat(target)
        window = [(end-i*step).isoformat() for i in range(1,5)]
        reason = "unknown"
        evidence = []
        for stamp in window:
            if stamp not in frames:
                reason = "outside_cache" if len(history)==512 and stamp<history[0]["stamp"] else "gap"
                if stamp < row["anchor"]:
                    reason = "warmup"
                evidence = [stamp]
                break
            frame = frames[stamp]
            if frame["issues"]:
                reason, evidence = "invalid_input",[stamp,*frame["issues"]]
                break
            if any(r["first_seen"]>=target for r in frame["sources"].values()):
                reason, evidence = "late",[stamp]
                break
        result["recent"].append(dict(target=target,status="unissued",reason=reason,evidence=evidence))
    return result
