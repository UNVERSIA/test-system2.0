import json
import secrets
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import access
from app.main import app
from app.data_ingestion.monitor import Collector


@pytest.fixture
def station(tmp_path, monkeypatch):
    monkeypatch.delenv("WATER_GATEWAY_DIR", raising=False)
    filename = tmp_path/"staff.json"
    secret = secrets.token_urlsafe(24)
    users = [access.enroll(r, r, secret) for r in access.ROLES]
    filename.write_text(access.Policy(site="试验站", users=users).model_dump_json(), "utf8")
    monkeypatch.setenv("WATER_ACCESS_FILE", str(filename))
    register = dict(site="试验站", synthetic=False, points=[
        dict(tag="G1", name="甲烷", unit_id="odor_system", metric="ch4_concentration",
             unit="ppm", max_age_s=30)])
    (tmp_path/"register.json").write_text(json.dumps(register), "utf8")
    (tmp_path/"latest.csv").write_text("tag,timestamp,value,unit,quality\nG1,"+
        datetime.now(timezone.utc).isoformat()+",12,ppm,BAD\n", "utf8")
    with TestClient(app) as client:
        collector = Collector(tmp_path, tmp_path/"station.db", {"odor_system":"除臭"}, "试验站")
        collector.poll()
        app.state.monitor = collector
        yield client, secret, collector


URL = "/api/virtual-plant/monitor"


def login(client, name, password):
    resp = client.post("/api/access/login", json=dict(name=name, password=password))
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "no-store"
    return {"Authorization": "Bearer "+resp.json()["token"]}


def test_station_roles_and_sessions(station):
    client, secret, _ = station
    assert client.get("/api/access/status").json()["required"]
    assert client.get(URL).status_code == 401
    assert client.post("/api/access/login", json=dict(name="operator", password="invalid")).status_code == 401
    assert client.post("/api/access/login", json=dict(name="", password=secret)).text.find(secret) == -1
    for role in ["viewer","operator"]:
        auth = login(client,role,secret)
        assert client.get(URL,headers=auth).json()["site"] == "试验站"
        assert client.get("/api/virtual-plant/config",headers=auth).status_code == 200
        assert client.get("/api/virtual-plant/ingestion/archive",headers=auth).status_code == 403
        assert client.post("/api/virtual-plant/start",headers=auth).status_code == 403
        if role == "viewer":
            assert client.post(URL+"/review",headers=auth,json={}).status_code == 403
        assert client.post("/api/access/logout",headers=auth).status_code == 200
        assert client.get(URL,headers=auth).status_code == 401
    auth = login(client,"admin",secret)
    assert client.get("/api/virtual-plant/ingestion/archive",headers=auth).status_code == 200
    policy = app.state.access
    token = auth["Authorization"].split()[1]
    user, created, seen = policy.sessions[token]
    policy.sessions[token] = (user,created,seen-access.IDLE)
    assert client.get(URL,headers=auth).status_code == 401


def test_ack_close_and_persistence(station):
    client, secret, gateway = station
    auth = login(client,"operator",secret)
    def post(**data):
        return client.post(URL+"/review",headers=auth,json={**payload,**data})
    state = client.get(URL,headers=auth).json()
    event = state["events"][0]
    payload = dict(event_id=event["id"],revision=state["revision"],action="ack",note="已交接")
    assert post(note="  ").status_code == 422
    assert post(author="admin").status_code == 422
    assert post(action="close").status_code == 409
    assert post(revision="0"*64).status_code == 409
    assert post(event_id=900).status_code == 409
    assert post().json()["author"] == "operator"
    assert client.get(URL+"?pending=true",headers=auth).json()["events"][0]["reviews"][0]["action"] == "ack"
    assert post().status_code == 409
    assert post(action="close",note="复核完成").status_code == 200
    assert post(action="close").status_code == 409
    assert client.get(URL+"?pending=true",headers=auth).json()["events"] == []
    restart = Collector(gateway.folder,gateway.database,gateway.units,"试验站")
    restart.poll()
    view = restart.view()
    assert view["points"][0]["reason"] == "quality"
    assert [r["note"] for r in view["events"][0]["reviews"]] == ["已交接","复核完成"]
    assert view["events"][0]["evidence"] == event["evidence"]
    for site in [None, "其他厂"]:
        wrong = Collector(gateway.folder,gateway.database,gateway.units,site)
        wrong.poll()
        assert wrong.view()["status"] == "unauthorized"
        assert not wrong.view()["points"]


def test_disabled_policy_rejects_review_and_config_errors(monkeypatch,tmp_path):
    monkeypatch.delenv("WATER_ACCESS_FILE",raising=False)
    with TestClient(app) as client:
        assert client.post(URL+"/review",json=dict(event_id=1,action="ack",note="test",revision="0"*64)).status_code == 403
    monkeypatch.setenv("WATER_ACCESS_FILE",str(tmp_path/"missing.json"))
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass


def test_pilot_entry_requires_explicit_policy(monkeypatch):
    import runpy
    monkeypatch.delenv("WATER_ACCESS_FILE", raising=False)
    with pytest.raises(RuntimeError, match="WATER_ACCESS_FILE"):
        runpy.run_module("app.pilot")
    monkeypatch.setenv("WATER_ACCESS_FILE", "configured")
    monkeypatch.delenv("WATER_DATA_DIR", raising=False)
    with pytest.raises(RuntimeError, match="WATER_DATA_DIR"):
        runpy.run_module("app.pilot")
