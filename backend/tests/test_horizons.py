from datetime import timedelta
import pytest
from app.data_ingestion import horizons
from test_batch_gas import T0, calculate, frame, query


def series():
    return [(T0+timedelta(minutes=i*5),[float(i%7),0,0,0,2],float(i%9)) for i in range(160)]


def test_direct_forecast_cutoffs_and_heldout_isolation():
    rows=series()
    first=horizons.assess(rows,300,6)
    blocks=first["folds"]+[first["final"]]
    for block in blocks:
        assert block["train_end"]<=block["first_origin"]
        assert block["test_start"]-block["first_origin"]==timedelta(minutes=30)
    for a,b in zip(blocks,blocks[1:]):
        assert a["test_end"]<=b["first_origin"]
    changed=[(t,x,y+100 if i>=128 else y) for i,(t,x,y) in enumerate(rows)]
    second=horizons.assess(changed,300,6)
    assert first["folds"]==second["folds"]
    assert first["chosen"]==second["chosen"]
    assert first["radius"]!=second["radius"]
    for a,b in zip(first["final"]["predictions"],second["final"]["predictions"]):
        assert a["actual"]!=b["actual"]
        for k in horizons.AI+horizons.BASE:
            assert a[k]==b[k]
    with pytest.raises(ValueError):
        horizons.assess(rows[::-1],300,6)


def test_selection_requires_strict_wins(monkeypatch):
    rows=series()
    def mock(train,test):
        return {k:[y+(0 if k=="residual_forest" else 1) for _,_,y in test] for k in horizons.BASE+horizons.AI}
    monkeypatch.setattr(horizons,"predict",mock)
    assert horizons.assess(rows,300,3)["chosen"]=="residual_forest"
    monkeypatch.setattr(horizons,"predict",lambda train,test:{k:[1]*len(test) for k in horizons.BASE+horizons.AI})
    tied=horizons.assess(rows,300,3)
    assert tied["chosen"]=="persistence" and tied["wins"]["residual_forest"]==0


def test_no_stale_projection_or_mixed_points():
    rows=[r for i in range(154) for r in frame(i*5, .1+(i%4)*.001)]
    q=query(backtest=True)
    report=calculate(rows,q)
    output=report["outlook"]
    assert [item["windows"] for item in output["items"]]==[150,148,145]
    for item in output["items"]:
        p=item["projection"]
        assert p["target"]-report["end"]==timedelta(seconds=item["seconds"])
        assert 0<=p["lower"]<=p["value"]<=p["upper"]
        assert p["last"]==report["samples"][-1]["kg_ch4_h"]
    samples=report["samples"]
    assert not horizons.outlook(samples,300,report["end"]+timedelta(seconds=1))["items"]
    samples[-1]["included"]=False
    assert not horizons.outlook(samples,300,report["end"])["items"]
    samples[-1]["included"]=True
    for r in rows[-24:]:
        r.source_tag="new-"+r.source_tag
    result=calculate(rows,q)["outlook"]
    assert [item["windows"] for item in result["items"]]==[2,0,0]
    assert all("projection" not in item for item in result["items"])


def test_late_receipts_reduce_available_lead_and_exclude_training_targets():
    rows = series()
    step = timedelta(seconds=300)
    arrivals = {t:(t-step+timedelta(seconds=2), t+timedelta(seconds=2)) for t,x,y in rows}
    last = rows[-1][0]
    arrivals[last] = (last,last+timedelta(seconds=2))
    report = horizons.assess(rows,300,1,arrivals=arrivals)
    assert report["final"]["train_count"] == 127
    assert report["final"]["timing"]["expired"] == 1
    assert report["final"]["timing"]["timely"] == 31
    assert report["final"]["predictions"][-1]["remaining_s"] == 0
    changed = list(rows)
    t,x,y = changed[127]
    changed[127] = (t,x,y+100)
    repeated = horizons.assess(changed,300,1,arrivals=arrivals)
    assert repeated["folds"] == report["folds"]
    assert repeated["final"]["predictions"] == report["final"]["predictions"]


def test_expired_projection_never_shows_value():
    rows = [r for i in range(154) for r in frame(i*5,.1+(i%4)*.001)]
    report = calculate(rows,query())
    samples = report["samples"]
    for row in samples:
        row["ready_at"] = row["timestamp"] + timedelta(seconds=1)
    samples[-1]["ready_at"] = samples[-1]["timestamp"] + timedelta(seconds=300)
    items = horizons.outlook(samples,300,report["end"])["items"]
    assert items[0]["projection"]["value"] is None
    assert items[0]["projection"]["remaining_s"] == 0
    assert items[1]["projection"]["remaining_s"] == 600
    samples[0]["ready_at"] = None
    assert not horizons.outlook(samples,300,report["end"])["items"]
