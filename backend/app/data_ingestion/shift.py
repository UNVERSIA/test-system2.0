"""Reconstruct observed transitions and human reviews at a shift boundary."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3


def report(collector, revision, start, end=None):
    now = datetime.now(timezone.utc)
    end = end or now
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("班次时间必须含时区")
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if not timedelta() < end-start <= timedelta(days=1) or end > now:
        raise ValueError("选择已发生的时段，最长 24 小时")
    with collector.lock:
        if (collector.error or not collector.site or collector.key != revision
                or not 0 <= (now-collector.checked).total_seconds() <= 15):
            raise ValueError("网关或台账已变化，请刷新再试")
        register, checked = collector.register, collector.checked

    # Half-open interval. A sign-off at the end belongs to the next shift.
    # Keep a closed incident if it is still the tag's last observed abnormal state.
    with closing(sqlite3.connect(collector.database, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        records = db.execute("""
            WITH latest AS (
                SELECT tag, MAX(id) AS last_id FROM events
                WHERE revision=:rev AND checked<:until GROUP BY tag
            )
            SELECT e.id, e.tag, e.checked, e.state, l.state AS last_state,
                   l.checked AS last_change, e.id=l.id AS current_event,
                   a.author AS ack_by, a.created AS ack_at, a.note AS ack_note,
                   c.author AS closed_by, c.created AS closed_at, c.note AS close_note
            FROM events e JOIN latest t ON t.tag=e.tag JOIN events l ON l.id=t.last_id
            LEFT JOIN reviews a ON a.event_id=e.id AND a.action='ack' AND a.created<:until
            LEFT JOIN reviews c ON c.event_id=e.id AND c.action='close' AND c.created<:until
            WHERE e.revision=:rev AND e.state!='good' AND e.checked<:until
              AND (c.created IS NULL OR c.created>=:since OR e.id=l.id)
            ORDER BY (e.id=l.id AND c.created IS NOT NULL) DESC,
                     (c.created IS NULL) DESC, (e.id=l.id) DESC, e.id ASC LIMIT 5001
            """, dict(rev=revision, since=start.isoformat(), until=end.isoformat())).fetchall()
    if len(records) > 5000:
        raise ValueError("交接事件超过 5000 条，无法完整生成，请核查积压及班次范围")
    items = [dict(row) for row in records]
    for row in items:
        row["current_event"] = bool(row["current_event"])
        row["carry"] = row["checked"] < start.isoformat()
    return dict(schema="shift-v1", site=register.site, synthetic=register.synthetic,
                revision=revision, start=start, end=end, generated=now, last_poll=checked,
                new=sum(not r["carry"] for r in items),
                pending=sum(not r["closed_at"] for r in items),
                unresolved_tags=sum(r["current_event"] for r in items),
                closed_active=sum(r["current_event"] and bool(r["closed_at"]) for r in items),
                items=items)
