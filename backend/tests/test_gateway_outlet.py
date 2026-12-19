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
