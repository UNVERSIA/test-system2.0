import json
from pathlib import Path
from datetime import timedelta
import pytest
from test_monitor import create, csv_row, NOW

DEMO = Path(__file__).resolve().parents[2]/"data/demo/gateway-outlet.json"


def setup(folder, change=None):
    reg = json.loads(DEMO.read_text("utf8"))
    if change:
        change(reg)
    (folder/"register.json").write_text(json.dumps(reg), "utf8")
    return create(folder)


def sample(gw, age, stamps=(0,0,0,0), unit="m3/h", pressure=101325, quality="GOOD"):
    content = "tag,timestamp,value,unit,quality\n"
    for t, tag, value, u in zip(stamps, ["GAS-01","QG-01","TG-01","PG-01"],
                                 [2000,1000,20,pressure], ["ppm",unit,"°C","Pa"]):
        if t is not None:
            content += csv_row(value,t,tag,u,quality if tag=="TG-01" else "GOOD")
    (gw.folder/"latest.csv").write_text(content, "utf8")
    now = NOW + timedelta(seconds=age)
    gw.poll(now)
    return gw.view("GAS-01",now)


def test_exact_alignment_uses_last_arrival_and_stops_when_missing(tmp_path):
    gw = setup(tmp_path)
    initial = sample(gw,1,(0,0,0,None))["outlet"]
    assert not initial["current"] and "PG-01" in initial["issues"][0]
    value = sample(gw,10)["outlet"]["current"]
    assert value["delay_s"] == 10 and value["last_tags"] == ["PG-01"]
    assert value["sources"]["PG-01"]["value"] == 101.325
    assert value["sources"]["PG-01"]["first_seen"] == (NOW+timedelta(seconds=10)).isoformat()
    assert value["kg_ch4_h"] == pytest.approx(2*101325*.0160425/(8.314462618*293.15))
    missing = sample(gw,11,(0,None,0,0))["outlet"]
    assert not missing["current"] and missing["history"] == [value]
    skew = sample(gw,12,(0,1,1,1))["outlet"]
    assert not skew["current"] and len(skew["history"]) == 2
    assert not sample(gw,121,(1,1,1,1))["outlet"]["issues"]
    assert not sample(gw,122,(1,1,1,1))["outlet"]["current"]


@pytest.mark.parametrize("change,kw", [
    (lambda r:r["outlets"][0].update(confirmed_dry_absolute=False), {}),
    (lambda r:r["points"][1].update(unit="Nm3/h"), dict(unit="Nm3/h")),
    (None,dict(pressure=0)), (None,dict(quality="BAD"))])
def test_invalid_conditions_do_not_yield_rates(tmp_path,change,kw):
    result = sample(setup(tmp_path,change),1,**kw)["outlet"]
    assert result["issues"] and result["current"] is None
    assert result["history"][0]["kg_ch4_h"] is None


def test_shortest_deadline_applies_to_all_four(tmp_path):
    gw = setup(tmp_path,lambda r:r["points"][0].update(max_age_s=5))
    sample(gw,1,(0,0,0,None))
    late = sample(gw,6)["outlet"]["history"][0]
    assert late["delay_s"] == 6 and late["kg_ch4_h"] is None


@pytest.mark.parametrize("change", [
    lambda r:r["outlets"].append(dict(r["outlets"][0],location="B")),
    lambda r:r["outlets"][0].update(tags=["GAS-01"]*4),
    lambda r:r["points"][0].update(unit_id="other")])
def test_cross_binding_rejected(tmp_path, change):
    gw = setup(tmp_path,change)
    gw.units["other"]="另一单元"
    assert sample(gw,1)["status"] == "register"


def test_freeze_preserves_invalid_frames_and_recovers_after_restart(tmp_path,monkeypatch):
    from app.data_ingestion import gateway_batch, provenance, batch_gas
    for name in ("PROCESSED", "INCOMING", "QUARANTINE"):
        monkeypatch.setattr(provenance, name, tmp_path / name)
    gw = setup(tmp_path)
    for i in range(5):
        sample(gw,i*300+1,(i*300,)*4,quality="BAD" if i==2 else "GOOD")
    req = gateway_batch.Freeze(tag="GAS-01", revision=gw.key)
    now = NOW+timedelta(seconds=1201)
    record = gateway_batch.freeze(gw,req,now)
    assert record.record_count == 20 and record.source_classification == "DEIDENTIFIED_DEMO"
    report = batch_gas.analyze(batch_gas.BatchQuery(import_id=record.import_id,
        revision=record.revision, unit_id="odor_system", location="出口 A",
        max_gap_seconds=300,cadence_seconds=300,confirmed_dry_absolute=True))
    assert report["coverage"] == .5
    assert report["samples"][2]["kg_ch4_h"] is None
    assert report["covered_kg_ch4"] == pytest.approx(1.33381/6,rel=1e-4)
    with pytest.raises(ValueError):
        gateway_batch.freeze(gw,req,now+timedelta(seconds=16))
    with pytest.raises(ValueError):
        gateway_batch.freeze(gw,req.model_copy(update={"revision":"0"*64}),now)


def test_long_gateway_batch_feeds_backtest_after_restart(tmp_path, monkeypatch):
    import sqlite3
    from app.data_ingestion import gateway_batch, provenance, batch_gas
    for name in ("PROCESSED", "INCOMING", "QUARANTINE"):
        monkeypatch.setattr(provenance, name, tmp_path / name)
    gw = setup(tmp_path)
    sample(gw,1)
    with sqlite3.connect(gw.database) as db:
        rows = db.execute("SELECT * FROM readings").fetchall()
        for i in range(1,155):
            t = NOW + timedelta(seconds=i*300)
            for rev,tag,_,v,u,q,reason,_ in rows:
                db.execute("INSERT INTO readings VALUES(?,?,?,?,?,?,?,?)",
                    (rev,tag,t.isoformat(),v,u,q,reason,(t+timedelta(seconds=1)).isoformat()))
    restarted = create(tmp_path)
    view = sample(restarted,46501,(46500,)*4)
    assert len(view["outlet"]["history"]) == 120
    batch = gateway_batch.freeze(restarted, gateway_batch.Freeze(tag="TG-01",revision=gw.key),
                                 NOW+timedelta(seconds=46501))
    assert batch.record_count == 624
    report = batch_gas.analyze(batch_gas.BatchQuery(import_id=batch.import_id,
        revision=batch.revision,unit_id="odor_system",location="出口 A",max_gap_seconds=300,
        cadence_seconds=300,confirmed_dry_absolute=True,backtest=True))
    assert report["coverage"] == 1
    assert [r["windows"] for r in report["outlook"]["items"]] == [152,150,147]
    assert all(r["status"] == "evaluated" for r in report["outlook"]["items"])
    assert report["outlook"]["protocol"] == "gateway-availability-v1"
    for h in report["outlook"]["items"]:
        assert h["projection"]["remaining_s"] == h["seconds"]-1
        final = h["final"]
        assert final["timing"]["min_remaining_s"] == h["seconds"]-1
        assert final["timing"]["timely"] == final["count"]
        assert final["timing"]["timely_metrics"] == final["metrics"]
        for fold, following in zip(h["folds"], h["folds"][1:]+[final]):
            assert fold["test_ready"] <= following["first_origin"]
            assert fold["train_ready"] <= fold["first_origin"]
        assert final["train_ready"] <= final["first_origin"]
