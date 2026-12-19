"""Period audit of stored prospective outlet forecasts. Never refit or impute."""
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
import json
from math import isfinite, sqrt
import sqlite3

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import gas

LOCAL = timezone(timedelta(hours=8))
DAY = timedelta(days=1)
METHODS = ("persistence", "rolling_mean", "residual_forest", "relative_forest")


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern="^[a-f0-9]{64}$")
    tag: str = Field(min_length=1, max_length=96)
    start: date
    end: date
    min_lead_s: int = Field(default=0, ge=0, le=86400, strict=True)

    @model_validator(mode="after")
    def dates(self):
        if not 0 <= (self.end-self.start).days < 31 or self.start.year < 1900 or self.end.year > 9998:
            raise ValueError("时间范围应为 1 到 31 天")
        return self


class Stats:
    def __init__(self):
        self.counts = dict(due=0,unissued_observed=0,issued=0,off_grid=0,pending=0,invalid=0,missing=0,scored=0,
                           timely=0,paired=0,eligible=0,incompatible=0)
        self.errors = {k:[0.,0.,0.] for k in METHODS}
        self.lead_sum = 0.
        self.minimum = None
        self.unissued_peak = None

    def add(self, lead, status, errors, threshold):
        c = self.counts
        c["issued"] += 1
        c[status] += 1
        self.minimum = lead if self.minimum is None else min(self.minimum,lead)
        self.lead_sum += lead
        c["timely"] += int(lead >= threshold)
        if errors is None:
            return
        c["paired"] += 1
        if lead < threshold:
            return
        c["eligible"] += 1
        for method, delta in errors.items():
            acc = self.errors[method]
            acc[0] += abs(delta)
            acc[1] += delta**2
            acc[2] += delta

    def report(self):
        c = self.counts
        n = c["eligible"]
        metrics = {k:dict(mae=a/n,rmse=sqrt(b/n),bias=d/n)
                   for k,(a,b,d) in self.errors.items()} if n else {}
        return dict(**c,unissued_peak_kg_ch4_h=self.unissued_peak,unissued=c["due"]-c["issued"],min_lead_s=self.minimum,
                    mean_lead_s=self.lead_sum/c["issued"] if c["issued"] else None,metrics=metrics)


def trials(db, key, group, start, end):
    # The target key is immutable. Release each read lock before decoding a batch.
    cursor = start.isoformat()
    op = ">="
    while True:
        rows = db.execute(f"""SELECT target,issued,forecast,status,result FROM shadow_trials
            WHERE revision=? AND outlet=? AND target{op}? AND target<?
            ORDER BY target LIMIT 256""",(key,group,cursor,end.isoformat())).fetchall()
        if not rows:
            return
        yield from rows
        cursor,op = rows[-1][0],">"


def compare(payload, actual):
    if payload["protocol"]!="outlet-shadow-v1" or payload["formula"]!=gas.VERSION:
        return "incompatible",None
    estimates = payload["estimates"]
    if not all(k in estimates for k in METHODS):
        return "scored",None
    errors = {k:estimates[k]-actual for k in METHODS}
    if not all(isfinite(x) for x in errors.values()):
        raise ValueError("预测记录包含无效数值")
    return "scored",errors


def report(collector, request):
    with collector.lock:
        if collector.error or collector.key != request.revision:
            raise ValueError("网关不可用或台账已变更，请刷新")
        reg = collector.register
        outlet = next((o for o in reg.outlets if request.tag in o.tags and o.shadow_cadence_s),None)
        if not outlet:
            raise ValueError("该出口尚未启用试预测")
    group = outlet.tags[0]
    step = timedelta(seconds=outlet.shadow_cadence_s)
    start = datetime.combine(request.start,time.min,LOCAL).astimezone(timezone.utc)
    end = datetime.combine(request.end,time.min,LOCAL).astimezone(timezone.utc)+DAY
    total = Stats()
    daily = {}
    with closing(sqlite3.connect(collector.database.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        row = db.execute("""SELECT anchor,checked FROM shadow_schedule WHERE revision=? AND outlet=?""",
                         (request.revision,group)).fetchone()
        if not row:
            raise ValueError("尚未建立采样时间表")
        anchor, checked = map(datetime.fromisoformat,row)
        for i in range((request.end-request.start).days+1):
            day = start+i*DAY
            first = max(1,-((anchor-day)//step))
            last = (min(checked,day+DAY-timedelta(microseconds=1))-anchor)//step
            stats = Stats()
            stats.counts["due"] = max(0,last-first+1)
            total.counts["due"] += stats.counts["due"]
            daily[request.start+i*DAY] = stats
        # Databases from earlier releases may not yet have the observation ledger.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shadow_unissued'").fetchone():
            for stamp, rate in db.execute("""SELECT target,kg_ch4_h FROM shadow_unissued u
                    WHERE revision=? AND outlet=? AND target>=? AND target<? AND checked<=?
                    AND formula=? AND NOT EXISTS (SELECT 1 FROM shadow_trials t
                    WHERE t.revision=u.revision AND t.outlet=u.outlet AND t.target=u.target)""",
                    (request.revision,group,start.isoformat(),end.isoformat(),checked.isoformat(),gas.VERSION)):
                target = datetime.fromisoformat(stamp)
                if target<=anchor or target>checked or (target-anchor)%step:
                    continue
                for stats in (daily[target.astimezone(LOCAL).date()],total):
                    stats.counts["unissued_observed"] += 1
                    stats.unissued_peak = max(rate,stats.unissued_peak or 0.)
        for t,issued,forecast,status,result in trials(db,request.revision,group,start,end):
            target = datetime.fromisoformat(t)
            if target>checked:
                break
            if target<=anchor:
                continue
            day = daily[target.astimezone(LOCAL).date()]
            if (target-anchor)%step:
                day.counts["off_grid"] += 1
                total.counts["off_grid"] += 1
                continue
            lead = (target-datetime.fromisoformat(issued)).total_seconds()
            if not 0 < lead <= outlet.shadow_cadence_s:
                raise ValueError("试预测时间异常，请检查源记录")
            outcome = json.loads(result) if result else None
            # A later poll can settle a pending target during pagination.
            if outcome and datetime.fromisoformat(outcome["checked"])>checked:
                status="pending"
            errors = None
            if status=="scored":
                status,errors = compare(json.loads(forecast),outcome["kg_ch4_h"])
            for stats in (day,total):
                stats.add(lead,status,errors,request.min_lead_s)
    return dict(schema="shadow-period-v1",site=reg.site,synthetic=reg.synthetic,
                location=outlet.location,tags=outlet.tags,unit_id=next(p.unit_id for p in reg.points if p.tag==group),
                query=request.model_dump(mode="json"),timezone="UTC+08:00",unit="kg CH4/h",
                cadence_s=outlet.shadow_cadence_s,formula=gas.VERSION,protocol="outlet-shadow-v1",
                first_target=(anchor+step).isoformat(),as_of=checked.isoformat(),
                total=total.report(),days=[dict(date=d.isoformat(),**s.report()) for d,s in daily.items()])
