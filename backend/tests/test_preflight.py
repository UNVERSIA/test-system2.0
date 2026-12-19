import json
from app.data_ingestion.preflight import inspect, LIMIT
from test_gateway_outlet import DEMO, NOW
from test_access import station, login, URL

REGISTER = DEMO.read_bytes()
STAMP = NOW.isoformat()
CSV = f"""tag,timestamp,value,unit,quality
GAS-01,{STAMP},2000,ppm,GOOD
QG-01,{STAMP},1000,m3/h,GOOD
TG-01,{STAMP},20,°C,GOOD
PG-01,{STAMP},101325,Pa,GOOD
"""


def report(csv=CSV,reg=REGISTER):
    return inspect(reg,csv.encode(),{"odor_system"},now=NOW)


def test_outlet_checks_share_gateway_rules():
    clean = report()
    assert clean["readable"] and clean["usable"]==4 and not clean["issue_count"]
    assert clean["outlets"][0]["ready"] and "101325" not in json.dumps(clean)
    for csv in (CSV.replace("101325","0"), CSV.replace(STAMP,"2026-11-30T23:59:59Z",1)):
        result = report(csv)
        assert result["usable"]==4 and not result["outlets"][0]["ready"]
    reg = json.loads(REGISTER)
    reg["outlets"][0]["confirmed_dry_absolute"]=False
    assert not report(reg=json.dumps(reg).encode())["outlets"][0]["ready"]
    reg["outlets"]=[]
    reg["points"].pop()
    result = report(CSV.split("PG-01")[0],json.dumps(reg).encode())
    assert "绝压" in result["issues"][0]["message"] and result["usable"]==3


def test_row_diagnostics_and_whole_file_rejection():
    broken = CSV.replace("ppm","%").replace("20,°C,GOOD","20,°C,BAD").split("PG-01")[0]
    result = report(broken)
    assert result["readable"] and result["usable"]==1
    assert [p["reason"] for p in result["points"]]==["unit","good","quality","absent"]
    for csv in (CSV+"extra\n",CSV+CSV.splitlines()[1],CSV.replace(STAMP,"2026-12-01T00:00:00",1),
                CSV.replace("QG-01","XXXX"),CSV.replace("timestamp","time")):
        result=report(csv)
        assert not result["readable"] and result["usable"]==0
        assert result["issues"][0]["kind"]=="block"
    assert report(CSV.replace(STAMP,"2026-11-30T22:00:00Z"))["usable"]==0
    assert report("x"*(LIMIT+1))["issue_count"]==1
    many = report(CSV+"extra\n"*400)
    assert len(many["issues"])==300 and many["issue_count"]==401 and not many["readable"]
    assert many["outlets"][0]["issues"]==["快照整体未通过"]
    assert report(reg=b'{"points":[]}')["issue_count"]>0
    assert not report(reg=REGISTER.replace(b"odor_system",b"unknown"))["readable"]


def test_station_preflight_isolated_and_admin_only(station):
    client,password,collector=station
    before = collector.database.read_bytes()
    reg = json.loads(REGISTER)
    reg.update(site="试验站",synthetic=False)
    raw = json.dumps(reg,ensure_ascii=False).encode("utf-8-sig")
    url = URL+"/preflight?register_bytes="+str(len(raw))
    for role in ("viewer","operator","admin"):
        headers = login(client,role,password)
        answer = client.post(url,content=raw+CSV.encode(),headers=headers)
        if role!="admin":
            assert answer.status_code==403
            continue
        assert answer.status_code==200 and answer.json()["readable"]
        assert client.post(url,content=raw+b"x"*(LIMIT+1),headers=headers).status_code==413
        assert client.post(url,content=raw,headers=headers).status_code==400
    assert collector.database.read_bytes()==before
    assert not inspect(raw,CSV.encode(),{"odor_system"})["readable"]
    assert not inspect(raw,CSV.encode(),{"odor_system"},"其他厂")["readable"]
