from datetime import timedelta
from pathlib import Path
import shutil

import pytest
from fastapi.testclient import TestClient

from app import recovery
from app.data_ingestion import ledger, provenance
from app.main import app
from test_batch_gas import BASE, T0
from test_recovery import station

DEMO = Path(__file__).parents[2] / "data/demo"
RAW = (DEMO / "period_ledger.csv").read_bytes()
SITE = "核算验证厂"


def test_ledger_ranges_and_quality():
    start = T0 - timedelta(hours=8)
    end = start + timedelta(hours=1)
    rows = ledger.parse(RAW, SITE)
    values, trace, issues = ledger.aggregate(rows, start, end)
    assert not issues and trace["lines"] == [2,3]
    assert trace["peak_lines"]["cod"] == 3
    assert values == dict(volume=1000,energy=425,cost=681,cod=33,nh3=2,tn=12,tp=.3)
    for records, a, b in [(rows,start+timedelta(minutes=5),end),(rows[:1],start,end),
                          (rows[1:],start,end),(rows[:1]+rows[2:],start,end+timedelta(hours=1))]:
        values, _, issues = ledger.aggregate(records,a,b)
        assert issues and all(v is None for v in values.values())
    bad = ledger.parse(RAW.replace(b"GOOD",b"BAD",1),SITE)
    assert "质量异常" in ledger.aggregate(bad,start,end)[2][0]
    missing = ledger.parse(RAW.replace(b",0.3",b",",1),SITE)
    assert ledger.aggregate(missing,start,end)[0]["tp"] is None
    with pytest.raises(ValueError,match="厂站"):
        ledger.parse(RAW,"其他厂")
    with pytest.raises(ValueError,match="重复"):
        ledger.parse(RAW+RAW.splitlines(keepends=True)[1],SITE)
    for token in [b"-1",b"NaN",b"1e20",b"true"]:
        with pytest.raises(ValueError):
            ledger.parse(RAW.replace(b",480,",b","+token+b",",1),SITE)
    with pytest.raises(ValueError,match="时区"):
        ledger.parse(RAW.replace(b"+08:00",b""),SITE)


def test_ledger_roundtrip_and_backup(station,tmp_path,monkeypatch):
    (station/"station.json").write_text('{"format":1,"site":"核算验证厂"}',encoding="utf8")
    gas=DEMO/"deidentified_outlet_series.csv"
    with TestClient(app) as client:
        uid=client.post(BASE+"/upload",files={"file":(gas.name,gas.read_bytes(),"text/csv")}).json()["import_id"]
        try:
            req=dict(import_id=uid)
            m=client.post(BASE+"/detect",json=req).json()
            assert client.post(BASE+"/mapping",json=dict(req,timestamp_column=m["timestamp_column"],mappings=m["mappings"])).is_success
            assert client.post(BASE+"/standardize",json=dict(req,site=SITE)).is_success
            rev=client.get(BASE+"/imports/"+uid).json()["revision"]
            endpoint=BASE+f"/archive/{uid}/ledgers"
            files={"file":("ledger.csv",RAW,"text/csv")}
            assert client.post(endpoint,params=dict(revision="old"),files=files).status_code==422
            url=endpoint+"?revision="+rev
            with monkeypatch.context() as patch:
                other=tmp_path/"other"
                recovery.initialize(other,"其他厂")
                patch.setattr(ledger.storage,"DATA",other)
                assert client.post(url,files=files).status_code==422
            version=client.post(url,files=files).json()
            assert client.post(url,files=files).json()==version
            assert client.get(url).json()==[version]
            query=dict(ledger_sha256=version["sha256"],confirmed=True,minutes=60,
                       outlet=dict(import_id=uid,revision=rev,unit_id="odor_system",location="A",max_gap_seconds=300),
                       limits=dict(volume=900,energy=510,cost=820,cod=32,nh3=4,tn=16,tp=.5,source="测试"),
                       periods=[dict(name=str(i),start=f"2026-01-01T0{i}:00:00+08:00") for i in range(2)])
            compare=BASE+"/archive/compare-periods"
            result=client.post(compare,json=query).json()
            assert result["feasible"]==1 and result["results"][0]["violations"]==["COD超过上限"]
            assert result["results"][1]["intensity"]["cost"]==650
            query["periods"][0]["cost"]=1
            assert client.post(compare,json=query).status_code==422
            del query["periods"][0]["cost"]
            folder=provenance.processed_dir(uid)
            shutil.copytree(folder,station/"processed"/uid)
            shutil.copytree(provenance.incoming_dir(uid),station/"incoming"/uid)
            backup=tmp_path/"backup"
            dest=tmp_path/"restored"
            key=recovery.create(station,backup,SITE)["manifest_sha256"]
            recovery.restore(backup,dest,SITE,key)
            assert next((dest/"processed"/uid).glob("ledger-*.csv")).read_bytes()==RAW
            with monkeypatch.context() as patch:
                patch.setattr(ledger.storage,"DATA",other)
                assert client.post(compare,json=query).status_code==422
                patch.setattr(ledger.storage,"DATA",dest)
                patch.setattr(provenance,"PROCESSED",dest/"processed")
                patch.setattr(provenance,"INCOMING",dest/"incoming")
                assert client.post(compare,json=query).json()==result
            next(folder.glob("ledger-*.csv")).write_bytes(RAW+b" ")
            assert client.post(compare,json=query).status_code==422
        finally:
            client.delete(BASE+"/imports/"+uid)
