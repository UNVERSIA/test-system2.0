import json
import sqlite3
from contextlib import closing
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.data_ingestion import gas, shadow_period as period
from test_shadow import trial, enabled
from test_gateway_outlet import NOW, setup, sample


def query(gw, **kwargs):
    values = dict(tag="TG-01",revision=gw.key,start=NOW.date(),end=NOW.date())
    return period.Query(**{**values,**kwargs})


def test_read_live_and_skip_future_and_unmatched(tmp_path):
    gw = trial(tmp_path)
    q = query(gw)
    before = period.report(gw,q)
    assert before["total"]["due"]==3 and before["total"]["issued"]==0
    sample(gw,241,(240,)*4)
    total = period.report(gw,q)["total"]
    assert total["issued"]==total["scored"]==1 and total["paired"]==0
    assert total["unissued"]==3 and total["metrics"]=={}
    assert total["min_lead_s"]==58
    with pytest.raises(ValueError):
        period.report(gw,query(gw,revision="0"*64))
    with pytest.raises(ValidationError):
        query(gw,end=NOW.date()+timedelta(days=31))
    with pytest.raises(ValidationError):
        query(gw,min_lead_s=-1)


def test_month_grid_midnight_pagination_and_matched_metrics(tmp_path):
    gw = setup(tmp_path,enabled)
    # First target falls exactly at midnight in UTC+8.
    origin = NOW + timedelta(hours=15,minutes=59)
    sample(gw,57541,(57540,)*4)
    checked = origin+timedelta(minutes=305)
    with closing(sqlite3.connect(gw.database)) as db, db:
        db.execute("UPDATE shadow_schedule SET checked=?",(checked.isoformat(),))
        for i in range(1,306):
            if i==4:
                continue
            target = origin+timedelta(minutes=i,seconds=int(i==3))
            issued = target-timedelta(seconds=10 if i==2 else 40)
            status = {5:"missing",6:"invalid"}.get(i,"scored")
            forecast = dict(protocol="outlet-shadow-v1",formula="older" if i==8 else gas.VERSION,
                            estimates=dict(persistence=0.,rolling_mean=4.,residual_forest=1.,relative_forest=3.))
            result = dict(kg_ch4_h=2.,checked=(checked+timedelta(seconds=int(i==7))).isoformat())
            db.execute("INSERT INTO shadow_trials VALUES(?,?,?,?,?,?,?)",
                       (gw.key,"GAS-01",target.isoformat(),issued.isoformat(),json.dumps(forecast),
                        status,json.dumps(result)))
    q = query(gw,end=NOW.date()+timedelta(days=1),min_lead_s=30)
    r = period.report(gw,q)
    t = r["total"]
    assert r["days"][0]["due"]==0 and r["days"][1]["due"]==305
    assert t["due"]==305 and t["issued"]==303 and t["off_grid"]==1 and t["unissued"]==2
    assert t["pending"]==t["missing"]==t["invalid"]==t["incompatible"]==1
    assert t["timely"]==302 and t["paired"]==299 and t["eligible"]==298
    assert t["metrics"]["persistence"]==dict(mae=2.,rmse=2.,bias=-2.)
    assert t["metrics"]["relative_forest"]==dict(mae=1.,rmse=1.,bias=1.)
    assert period.report(gw,query(gw))["total"]["due"]==0
    assert period.report(gw,q.model_copy(update={"min_lead_s":41}))["total"]["metrics"]=={}


def test_actual_grid_across_days_and_missing_target(tmp_path):
    gw=trial(tmp_path)
    sample(gw,86401,(86400,)*4)
    report=period.report(gw,query(gw,end=NOW.date()+timedelta(days=1)))
    assert [r["due"] for r in report["days"]]==[959,481]
    assert report["total"]["missing"]==1 and report["total"]["unissued"]==1439

def test_unissued_valid_only_preserved_across_restart(tmp_path):
    gw = trial(tmp_path)
    sample(gw,241,(240,)*4)
    sample(gw,301,(300,)*4,quality="BAD")
    sample(gw,332,(330,)*4)
    sample(gw,361,(360,360,None,360),pressure=110000)
    sample(gw,366,(360,)*4,pressure=110000)
    sample(gw,368,(360,)*4,pressure=110000)
    with closing(sqlite3.connect(gw.database)) as db, db:
        rows = db.execute("SELECT target,kg_ch4_h,sources FROM shadow_unissued ORDER BY target").fetchall()
        assert len(rows)==4 and len(json.loads(rows[-1][2]))==4
        assert rows[-1][0]==(NOW+timedelta(seconds=360)).isoformat()
        db.execute("DELETE FROM readings")
    gw = setup(tmp_path,enabled)
    sample(gw,421,(420,)*4,unit="wrong")
    report = period.report(gw,query(gw))
    total = report["total"]
    assert total["unissued"]==6 and total["unissued_observed"]==4
    assert report["days"][0]["unissued_peak_kg_ch4_h"]==rows[-1][1]>rows[0][1]
    assert total["issued"]==total["scored"]==1
    with closing(sqlite3.connect(gw.database)) as db:
        db.execute("DROP TABLE shadow_unissued")
    legacy = period.report(gw,query(gw))["total"]
    assert legacy["unissued_observed"]==0 and legacy["unissued_peak_kg_ch4_h"] is None


def test_threshold_accounting():
    stats = period.Stats(2.)
    stats.observe(2.)
    stats.observe(2., {"persistence":2.}, False)
    stats.observe(2., {"persistence":1.}, True)
    stats.observe(2., dict.fromkeys(period.METHODS, 2.), True)
    stats.observe(1., dict.fromkeys(period.METHODS, 2.), True)
    h = stats.high
    assert (h["observed_high"], h["unissued_high"], h["paired_high"]) == (4,1,1)
    assert h["methods"]["persistence"] == dict(hit=1, below=1, late=1, unavailable=0,
        false_positive=1, true_negative=0, paired_hit=1, paired_false_positive=1)
    assert h["methods"]["relative_forest"]["unavailable"] == 2


def test_threshold_query(tmp_path):
    gw = trial(tmp_path)
    for bad in [0, -1, float("inf"), True, "2"]:
        with pytest.raises(ValidationError):
            query(gw, high_kg_ch4_h=bad)
    sample(gw,241,(240,)*4)
    sample(gw,301,(300,)*4,quality="BAD")
    r = period.report(gw,query(gw,high_kg_ch4_h=1., min_lead_s=59))
    h = r["total"]["high"]
    assert h == r["days"][0]["high"]
    assert (h["observed_high"],h["unissued_high"],h["unknown"]) == (4,3,1)
    assert h["methods"]["persistence"]["late"] == 1
    assert h["methods"]["relative_forest"]["unavailable"] == 1
    assert period.report(gw,query(gw))["total"]["high"] is None


def test_trend_comparison_before_forest_and_legacy(tmp_path):
    gw = trial(tmp_path)
    view = sample(gw,241,(240,)*4)
    trial_data = view["outlet"]["shadow"]["trials"][0]
    side = trial_data["comparison"]
    assert side["samples"] == 4 and side["source"] == "persistence"
    assert side["ses"] == pytest.approx(trial_data["estimates"]["persistence"])
    total = period.report(gw,query(gw,high_kg_ch4_h=1.))["total"]
    assert total["paired"] == 0 and total["metrics"] == {}
    assert total["trend"]["n"] == total["trend"]["fallback"] == 1
    assert total["trend"]["methods"]["hybrid"]["hits"] == 1
    assert period.report(gw,query(gw,min_lead_s=59))["total"]["trend"]["n"] == 0
    with closing(sqlite3.connect(gw.database)) as db, db:
        payload = json.loads(db.execute("SELECT forecast FROM shadow_trials").fetchone()[0])
        del payload["comparison"]
        db.execute("UPDATE shadow_trials SET forecast=?", (json.dumps(payload),))
    legacy = period.report(gw,query(gw))["total"]
    assert legacy["trend"]["n"] == 0 and legacy["scored"] == 1


def test_trend_reset_after_bad_or_gap(tmp_path):
    from test_shadow import issue
    gw = setup(tmp_path,enabled)
    for i in (0,1,2,3,4,6,7,8,9):
        sample(gw,i*60+1,(i*60,)*4,pressure=100000+i*1000,quality="BAD" if i==3 else "GOOD")
    issue(gw,542)
    row = sample(gw,543,(540,)*4,pressure=109000)["outlet"]["shadow"]["trials"][0]
    assert row["comparison"]["samples"] == 4
    expected = row["inputs"][0]["rate"]
    for r in row["inputs"][1:]:
        expected = .7*expected+.3*r["rate"]
    assert row["comparison"]["ses"] == pytest.approx(expected)


def test_rises_across_midnight_and_gaps():
    from app.data_ingestion.rise import RiseAudit
    audit = RiseAudit(timedelta(minutes=1), 2., 30, ("persistence","hybrid","ses"))
    payload = dict(estimates=dict(persistence=1.),comparison=dict(version="trend-v1",
                   ses=2.,source="persistence"))
    for i,value in [(0,2.),(1,1.),(2,2.),(3,5.),(5,3.),(6,1.),(7,2.),(8,1.),(9,2.)]:
        t = NOW+timedelta(hours=16,minutes=i-2)
        if i==7:
            audit.add(t,value)
        else:
            audit.add(t,value,payload,29 if i==9 else 30)
    r = audit.report()
    assert (r["runs"],r["eligible"],r["left_unknown"],r["right_unknown"]) == (5,3,2,2)
    assert r["methods"]["ses"] == dict(hit=1,below=0,late=1,unissued=1,unavailable=0,min_hit_lead_s=30)
    assert r["methods"]["hybrid"]["below"]==1
    assert r["recent"][3]["samples"]==2 and r["recent"][3]["peak"]==5.
    assert r["recent"][3]["right_unknown"]


def test_rises_merge_ledger_and_trials(tmp_path):
    gw = trial(tmp_path)
    sample(gw,241,(240,)*4,pressure=120000)
    sample(gw,301,(300,)*4,pressure=120000)
    sample(gw,361,(360,)*4)
    sample(gw,421,(420,)*4,pressure=120000)
    r = period.report(gw,query(gw,high_kg_ch4_h=1.5))["rises"]
    assert r["eligible"]==2 and r["runs"]==2
    assert r["methods"]["persistence"]["unissued"]==1
    assert r["methods"]["hybrid"]["below"]==1
    assert r["recent"][1]["samples"]==2
    assert period.report(gw,query(gw))["rises"] is None


def test_rise_detail_limit():
    from app.data_ingestion.rise import RiseAudit
    audit = RiseAudit(timedelta(seconds=1), 1., 0, ("ses",))
    for i in range(100):
        audit.add(NOW+timedelta(seconds=i),float(i%2))
    assert audit.report()["eligible"]==50 and len(audit.report()["recent"])==30


def test_matched_onsets_only_follow_low_and_preserve_legacy():
    from app.data_ingestion.rise import RiseAudit
    audit = RiseAudit(timedelta(seconds=1), 2., 10, ("hybrid","adaptive"))
    legacy = dict(estimates={"persistence":1.},comparison=dict(version="trend-v1",
                  ses=1.,source="persistence"))
    pair = dict(**legacy,slope=dict(version="adaptive-slope-v1",estimate=2.,informative=10,weight=.5))
    for i,value in [(0,1),(1,1),(2,2),(3,3),(4,1),(5,2),(6,1),(7,2),(8,1),(10,2)]:
        audit.add(NOW+timedelta(seconds=i),value,legacy if i==5 else pair,9 if i==7 else 10)
    r = audit.report()
    assert r["eligible"]==3 and r["left_unknown"]==1
    a = r["methods"]["adaptive"]
    assert (a["hit"],a["late"],a["unavailable"])==(1,1,1)
    p = r["paired"]
    assert (p["n"],p["rises"],p["disagreements"])==(2,1,2)
    assert p["methods"]["adaptive"]==dict(hit=1,false_positive=1)
    assert p["methods"]["hybrid"]==dict(hit=0,false_positive=0)
    assert [item["high"] for item in p["recent"]]==[True,False]


def test_adaptive_slope_ignores_pre_gap_data_and_clips():
    from app.data_ingestion.shadow import adaptive_slope
    x = [10., 1., 100., 1.]
    train = [(None,x,10.5)]*8
    assert adaptive_slope(train,x,12)["estimate"]==10.5
    assert adaptive_slope(train,x,11)["weight"]==0
    assert adaptive_slope(train,x,4)["samples"]==0
    assert adaptive_slope([(None,x,15.)]*60,x,64)["samples"]==48
    assert adaptive_slope([(None,x,15.)]*60,x,64)["weight"]==1
    assert adaptive_slope([(None,x,1.)]*8,x,12)["weight"]==0
    assert adaptive_slope(train,[.1,-2.,-2.,-2.],12)["estimate"]==0
