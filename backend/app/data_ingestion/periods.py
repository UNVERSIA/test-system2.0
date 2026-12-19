"""Read-only comparison of matched historical periods. No process controls."""
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, StrictBool

from . import batch_gas, gas, ledger

Amount = Annotated[float, Field(strict=True, ge=0, le=1e10, allow_inf_nan=False)]
Text = Annotated[str, Field(max_length=120)]
NAMES = {"cod":"COD", "nh3":"氨氮", "tn":"总氮", "tp":"总磷",
         "energy":"电耗", "cost":"运行费", "volume":"处理量"}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Measures(StrictModel):
    volume: Amount | None = None
    energy: Amount | None = None
    cost: Amount | None = None
    cod: Amount | None = None
    nh3: Amount | None = None
    tn: Amount | None = None
    tp: Amount | None = None
    source: Text = ""


class Period(Measures):
    name: Text = Field(min_length=1)
    start: AwareDatetime
    demo_kg: Amount | None = None


class Outlet(StrictModel):
    import_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: Text = Field(min_length=1)
    unit_id: Text = Field(min_length=1)
    location: Text = Field(min_length=1)
    max_gap_seconds: int = Field(strict=True, ge=1, le=86400)


class Study(StrictModel):
    outlet: Outlet | None = None
    ledger_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    confirmed: StrictBool = False
    minutes: int = Field(strict=True, ge=1, le=44640)
    limits: Measures
    periods: list[Period] = Field(min_length=2, max_length=12)


def dec(number):
    return Decimal(str(number))


def compare(study: Study):
    source = study.outlet
    if len(set(p.name for p in study.periods)) != len(study.periods):
        raise ValueError("工况名称不可重复")
    duration = timedelta(minutes=study.minutes)
    starts = [p.start.astimezone(timezone.utc) for p in study.periods]
    ordered = sorted(starts)
    if any(b-a < duration for a,b in zip(ordered,ordered[1:])):
        raise ValueError("比较时段不能重叠")
    provenance = {"mode":"synthetic", "label":"手填演示 · 非厂站记录"}
    if source:
        if not study.confirmed or any(p.demo_kg is not None for p in study.periods):
            raise ValueError("归档比较须确认口径且不接受手填甲烷量")
        batch, records = batch_gas.load(source.import_id, source.revision)
        provenance = {"mode":"archive","site":batch.site,"sha256":batch.sha256,
                      "label":"合成样例" if batch.source_classification=="DEIDENTIFIED_DEMO" else "未核实上传",
                      "formula":gas.VERSION,"integration":"adjacent-trapezoids-v1"}
    if study.ledger_sha256:
        if not source or any(p.source or any(getattr(p,k) is not None for k in NAMES) for p in study.periods):
            raise ValueError("台账模式仅用于归档，不能与手填工况混用")
        provenance["ledger"], intervals = ledger.load(batch, study.ledger_sha256)
    results, vectors = [], {}
    baseline_points = None
    for i,(p,start) in enumerate(zip(study.periods,starts)):
        try:
            end = start + duration
        except OverflowError as exc:
            raise ValueError("时段超出可用时间范围") from exc
        reasons, missing, margins = [], [], {}
        trace = None
        if study.ledger_sha256:
            totals, trace, issues = ledger.aggregate(intervals, start, end)
            missing.extend(issues)
            p = p.model_copy(update=dict(totals, source="运行台账"))
        if not study.limits.source:
            missing.append("缺约束来源")
        if not p.source:
            missing.append("缺工况来源")
        for key,label in NAMES.items():
            limit, value = getattr(study.limits,key), getattr(p,key)
            if limit is None or (key=="volume" and limit==0):
                missing.append("缺有效约束 · "+label)
            if value is None or (key=="volume" and value<0.001):
                missing.append("缺有效读数 · "+label)
            if limit is None or value is None:
                continue
            margin = dec(value)-dec(limit) if key=="volume" else dec(limit)-dec(value)
            margins[key] = float(margin)
            if margin<0:
                reasons.append(label+("低于下限" if key=="volume" else "超过上限"))
        mass, coverage, points = p.demo_kg, None, []
        if source:
            query = batch_gas.BatchQuery(**source.model_dump(), start=start, end=end,
                confirmed_dry_absolute=True, cadence_seconds=source.max_gap_seconds)
            try:
                report = batch_gas.calculate(records, query)
            except ValueError as exc:
                missing.append(str(exc))
            else:
                coverage = report["coverage"]
                if report["excluded_seconds"] or coverage != 1:
                    missing.append("甲烷时段覆盖不完整")
                else:
                    points = sorted((s["tag"],s["point"] or "",s["equipment"] or "")
                                    for s in report["samples"][0]["sources"])
                    if i==0:
                        baseline_points = points
                    elif points != baseline_points:
                        missing.append("与基准测点组合不一致")
                    mass = report["covered_kg_ch4"]
        elif mass is None:
            missing.append("缺演示甲烷量")
        metrics = None
        if mass is not None and p.volume is not None and p.volume>=0.001 and p.energy is not None and p.cost is not None:
            # All objectives use the same functional unit. Compare unrounded values.
            vector = tuple(dec(v)*1000/dec(p.volume) for v in (mass,p.energy,p.cost))
            metrics = dict(zip(("methane","energy","cost"),map(float,vector)))
            if not missing:
                vectors[i]=vector
        results.append(dict(name=p.name,start=start,end=end,kg=mass,coverage=coverage,points=points,
                            ledger=trace,margins=margins,missing=missing,violations=reasons,intensity=metrics,
                            difference=None,dominated_by=[],front=False))
    eligible = [i for i in vectors if not results[i]["violations"]] if 0 in vectors else []
    for i,v in vectors.items():
        if 0 in vectors:
            results[i]["difference"] = dict(zip(("methane","energy","cost"),
                (float(x-y) for x,y in zip(v,vectors[0]))))
        if i in eligible:
            better = [j for j in eligible if all(a<=b for a,b in zip(vectors[j],v)) and vectors[j]!=v]
            results[i].update(front=not better,dominated_by=[results[j]["name"] for j in better])
    return dict(method="period-pareto-v1", provenance=provenance, inputs=study.model_dump(),
                baseline_complete=0 in vectors, feasible=len(eligible), results=results,
                scope="同一排口、等时段的历史比较。按每千立方米处理水量折算，未校正负荷差异，不证明因果、合规或全厂减排。禁止直接用于控制。")
