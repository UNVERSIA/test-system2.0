from datetime import timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from app.data_ingestion import periods
from test_batch_gas import T0, frame


def payload():
    limits=dict(volume=100,energy=80,cost=100,cod=30,nh3=4,tn=10,tp=.5,source="synthetic")
    base=dict(limits,volume=200,energy=50,cost=60,demo_kg=2)
    rows=[dict(base,name=str(i),start=T0+timedelta(minutes=i*5),**changes)
          for i,changes in enumerate([{},{"demo_kg":1},{"demo_kg":.5,"cost":75},
              {"demo_kg":.1,"cod":31},{"tp":None},{"volume":100,"demo_kg":1}])]
    return dict(limits=limits,minutes=5,periods=rows)


def run(data):
    return periods.compare(periods.Study.model_validate(data))


def test_limits_ties_normalization_and_tradeoffs():
    data=payload()
    result=run(data)
    rows=result["results"]
    assert result["feasible"]==4
    assert [r["name"] for r in rows if r["front"]]==["1","2"]
    assert rows[0]["dominated_by"]==["1"]
    assert rows[1]["difference"]["methane"]==-5
    assert rows[5]["difference"]["methane"]==0
    assert rows[3]["margins"]["cod"]==-1 and rows[3]["violations"]
    assert rows[4]["missing"] and not rows[4]["front"]
    data["periods"][0]["demo_kg"]=1
    assert run(data)["results"][0]["front"]
    data["periods"][0]["source"]=""
    assert run(data)["feasible"]==0
    data["periods"][0]["source"]="sample"
    data["limits"]["energy"]=None
    assert run(data)["feasible"]==0
    data["limits"]["energy"]=0
    assert run(data)["feasible"]==0


def test_refuse_invalid_or_overlapping_periods():
    data=payload()
    for value in [False,-1,"8",float("inf")]:
        with pytest.raises(ValidationError):
            run(dict(data,limits=dict(data["limits"],energy=value)))
    data["periods"][1]["start"]=T0
    with pytest.raises(ValueError,match="重叠"):
        run(data)


def test_archive_verification_identity_and_gaps(monkeypatch):
    data=payload()
    data["outlet"]=dict(import_id="a"*32,revision="r",unit_id="odor_system",location="A",max_gap_seconds=300)
    with pytest.raises(ValueError,match="手填"):
        run(data)
    data["confirmed"]=True
    with pytest.raises(ValueError,match="手填"):
        run(data)
    for p in data["periods"]:
        del p["demo_kg"]
    batch=SimpleNamespace(site="X",sha256="hash",source_classification="DEIDENTIFIED_DEMO")
    rows=frame(0)+frame(5)+frame(10,0)+frame(20)+frame(25)+frame(30)
    for row in rows[-8:]:
        row.source_tag="changed"
    monkeypatch.setattr(periods.batch_gas,"load",lambda *_:(batch,rows))
    result=run(data)["results"]
    assert result[0]["coverage"]==1
    assert result[0]["kg"]==pytest.approx(.71574/12,rel=.001)
    assert result[1]["kg"]==result[0]["kg"]/2
    assert result[2]["missing"] and result[2]["kg"] is None
    assert "与基准测点组合不一致" in result[5]["missing"]
