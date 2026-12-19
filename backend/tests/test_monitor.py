import json
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
import pytest
from app.main import app
from app.data_ingestion import monitor

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
HEADER = "tag,timestamp,value,unit,quality\n"
POINT = dict(tag="CH4", name="甲烷", unit_id="odor_system", metric="ch4_concentration",
             unit="ppm", max_age_s=15)


def csv_row(value=100, seconds=0, tag="CH4", unit="ppm", quality="GOOD"):
    stamp = (NOW + timedelta(seconds=seconds)).isoformat()
    return f"{tag},{stamp},{value},{unit},{quality}\n"


def create(folder):
    return monitor.Collector(folder, folder/"cache.db", {"odor_system": "除臭系统"})


@pytest.fixture
def gateway(tmp_path):
    register = dict(site="示例站", synthetic=True, points=[POINT, dict(POINT, tag="B")])
    (tmp_path/"register.json").write_text(json.dumps(register), "utf8")
    return create(tmp_path)


def tick(gw, rows, second=0):
    source = gw.folder/"latest.csv"
    source.write_text(HEADER+rows, "utf8")
    content = source.read_bytes()
    now = NOW + timedelta(seconds=second)
    gw.poll(now)
    assert source.read_bytes() == content
    return gw.view("CH4", now)


def test_zero_absence_stale_heartbeat_and_restart(gateway):
    view = tick(gateway, csv_row(0))
    assert view["points"][0]["value"] == 0
    assert view["points"][1]["reason"] == "absent"
    view = tick(gateway, csv_row(0), 16)
    assert view["points"][0]["reason"] == "stale"
    assert view["points"][0]["value"] is None
    assert gateway.view(now=NOW+timedelta(seconds=35))["status"] == "offline"
    gw = create(gateway.folder)
    view = tick(gw, csv_row(200, 20), 21)
    assert view["points"][0]["unit"] == "%vol"
    assert [x["value"] for x in view["history"]] == [0, .02]
    (gw.folder/"latest.csv").unlink()
    gw.poll(NOW)
    assert gw.view(now=NOW)["status"] == "offline"
    assert not gw.view(now=NOW)["points"]


@pytest.mark.parametrize("args,reason", [
    (dict(value=""), "missing"), (dict(quality="BAD"), "quality"),
    (dict(unit="%vol"), "unit"), (dict(value=-1), "invalid"),
    (dict(value="nan"), "invalid"), (dict(value=1000001), "invalid")
])
def test_exclusion(gateway, args, reason):
    p = tick(gateway, csv_row(**args))["points"][0]
    assert p["value"] is None and p["reason"] == reason


@pytest.mark.parametrize("rows", [
    csv_row(seconds=1), csv_row().replace("+00:00", ""), csv_row(tag="other"),
    csv_row()+csv_row(), "", "x,y,z\n"
])
def test_fail_closed(gateway, rows):
    assert tick(gateway, rows)["status"] == "format"


def test_atomicity_history_and_revision(gateway):
    tick(gateway, csv_row()+csv_row(tag="B"))
    result = tick(gateway, csv_row(200, 1)+csv_row(99, tag="B"), 1)
    assert result["status"] == "conflict"
    assert tick(gateway, csv_row(300, 1), 1)["status"] == "connected"
    assert tick(gateway, csv_row(), 2)["status"] == "conflict"
    for i in range(2, 124):
        result = tick(gateway, csv_row(i, i), i)
    assert len(result["history"]) == 120
    assert result["history"][0]["value"] == .0004
    reg = gateway.folder/"register.json"
    reg.write_text(json.dumps(dict(site="新厂", synthetic=True, points=[POINT])), "utf8")
    result = tick(gateway, csv_row())
    assert len(result["history"]) == 1
    reg.write_text(json.dumps(dict(site="新厂", synthetic=True, points=[POINT, POINT])), "utf8")
    assert tick(gateway, csv_row())["status"] == "register"


def test_methane_change_uses_past_only(gateway):
    reg = gateway.folder/"register.json"
    reg.write_text(json.dumps(dict(site="示例", synthetic=True, points=[dict(POINT, change_limit=.05)])), "utf-8-sig")
    for i, ppm in enumerate([1000,1100,1200,1100,1000]):
        assert tick(gateway, csv_row(ppm, i), i)["change"]["status"] == "insufficient"
    report = tick(gateway, csv_row(1600, 5), 5)["change"]
    assert report["status"] == "review"
    assert report["baseline"] == pytest.approx(.11)
    assert report["delta"] == pytest.approx(.05)
    assert tick(gateway, csv_row(1100, 6), 6)["change"]["status"] == "within"
    assert tick(gateway, csv_row(9000, 22), 22)["change"]["status"] == "gap"
    assert tick(gateway, csv_row(9000, 23, quality="BAD"), 23)["change"]["status"] == "insufficient"


def test_api_isolated_and_read_only(gateway, monkeypatch):
    monkeypatch.setitem(globals(), "NOW", datetime.now(timezone.utc)-timedelta(seconds=1))
    monkeypatch.delenv("WATER_GATEWAY_DIR", raising=False)
    url = "/api/virtual-plant/monitor"
    with TestClient(app) as client:
        assert client.get(url).json()["status"] == "disabled"
        assert client.post(url).status_code == 405
        mode = client.get("/api/virtual-plant/state").json()["data_mode"]
        tick(gateway, csv_row())
        app.state.monitor = gateway
        gateway.poll()
        assert client.get(url+"?tag=CH4").json()["synthetic"]
        assert client.get("/api/virtual-plant/state").json()["data_mode"] == mode


def test_events_survive_restart_and_distinguish_freshness(gateway):
    one = tick(gateway, csv_row())
    assert [(e["tag"], e["state"]) for e in one["events"]] == [("B", "absent")]
    newer = create(gateway.folder)
    assert tick(newer, csv_row(), 10)["events"] == one["events"]
    stale = tick(newer, csv_row(), 16)
    assert stale["events"][0]["state"] == "stale"
    assert stale["events"][0]["evidence"]["value"] is None
    recovered = tick(newer, csv_row(200, 17), 17)
    assert recovered["events"][0]["state"] == "good"
    assert recovered["events"][0]["previous"] == "stale"
    assert len(recovered["events"]) == 3
    assert tick(newer, csv_row(200, 17), 18)["events"] == recovered["events"]
    assert tick(newer, csv_row(100, 17), 19)["status"] == "conflict"
    assert tick(newer, csv_row(200, 17), 20)["events"] == recovered["events"]


def test_review_is_captured_without_dashboard_and_retains_evidence(gateway):
    reg = gateway.folder/"register.json"
    cfg = dict(site="复核站", synthetic=True, points=[dict(POINT, change_limit=.05)])
    reg.write_text(json.dumps(cfg), "utf8")
    for i in range(6):
        (gateway.folder/"latest.csv").write_text(HEADER+csv_row(1000 if i<5 else 2000, i), "utf8")
        gateway.poll(NOW+timedelta(seconds=i))
    view = gateway.view(now=NOW+timedelta(seconds=5))
    assert view["points"][0]["review"]
    event = view["events"][0]
    assert event["state"] == "review"
    assert len(event["evidence"]["samples"]) == 6
    assert event["evidence"]["change"]["delta"] == pytest.approx(.1)
    assert tick(gateway, csv_row(2100, 6), 6)["events"] == [event]
    for i in range(7, 129):
        view = tick(gateway, csv_row(1000, i), i)
    assert view["events"][-1] == event
    assert view["events"][0]["state"] == "good"
    assert view["history"][0]["stamp"] > event["evidence"]["timestamp"]
    cfg["site"] = "另一站"
    reg.write_text(json.dumps(cfg), "utf8")
    assert tick(gateway, csv_row(1000, 129), 129)["events"] == []


def test_event_window_limited(gateway):
    gateway.site = "示例站"
    for i in range(60):
        view = tick(gateway, csv_row(1000, i, quality="BAD" if i%2 else "GOOD"), i)
    assert len(view["events"]) == 50
    assert view["events"][0]["id"] > view["events"][-1]["id"]
    assert view["more"]
    earlier = gateway.view(now=NOW+timedelta(seconds=60), before=view["events"][-1]["id"])
    assert not earlier["more"] and len(earlier["events"]) == 10
    assert earlier["events"][0]["id"] < view["events"][-1]["id"]
    pending = gateway.view(now=NOW+timedelta(seconds=60), pending=True)
    assert all(event["state"] != "good" for event in pending["events"])
    assert len(pending["events"]) == 31


def test_first_seen_survives_duplicates_restart_and_conflict(gateway):
    a = tick(gateway, csv_row(200), 3.25)
    first = a["history"][0]
    assert first["delay_s"] == 3.25
    assert tick(create(gateway.folder), csv_row(200), 25)["history"][0] == first
    assert tick(gateway, csv_row(201), 26)["status"] == "conflict"
    result = tick(gateway, csv_row(300, 10, quality="BAD"), 27)
    assert result["timing"] == dict(known=2, unknown=0, late=1, p95_s=17, maximum_s=17)
    assert result["history"][0] == first


def test_legacy_readings_have_unknown_arrival(gateway):
    import sqlite3
    tick(gateway, csv_row())
    with sqlite3.connect(gateway.database) as db:
        db.execute("ALTER TABLE readings DROP COLUMN first_seen")
    view = tick(gateway, csv_row(), 4)
    assert view["timing"]["unknown"] == 1 and view["timing"]["p95_s"] is None
    assert view["history"][0]["first_seen"] is None
    assert tick(gateway, csv_row(100, 5), 20)["timing"]["late"] == 0


def test_delayed_sample_cannot_seed_methane_review(gateway):
    cfg = dict(site="复核站", synthetic=True, points=[dict(POINT, change_limit=.05)])
    (gateway.folder/"register.json").write_text(json.dumps(cfg), "utf8")
    for i in range(6):
        view = tick(gateway, csv_row(2000 if i == 5 else 100, i*5), max(16, i*5))
    assert view["change"]["status"] == "timing"
    assert not view["points"][0]["review"]
    assert tick(gateway, csv_row(2000, 30), 30)["change"]["status"] == "review"

def test_shift_boundaries_and_recovery(gateway):
    from app.data_ingestion.shift import report
    import sqlite3
    gateway.site = "示例站"
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    end = start + timedelta(minutes=30)
    def frame(stamp, unit):
        src = f"CH4,{stamp.isoformat()},100,{unit},GOOD\n"
        (gateway.folder/"latest.csv").write_text(HEADER+src, "utf8")
        gateway.poll(stamp)
    frame(start-timedelta(minutes=1), "%")
    frame(start, "ppm")
    frame(end, "%")
    frame(datetime.now(timezone.utc), "ppm")
    with sqlite3.connect(gateway.database) as db:
        event = db.execute("SELECT id FROM events WHERE tag='B'").fetchone()[0]
        for action, stamp in [("ack", start), ("close", end)]:
            db.execute("INSERT INTO reviews VALUES(?,?,?,?,?)",
                       (event, action, "staff", action, stamp.isoformat()))
    data = report(gateway, gateway.key, start, end)
    assert data["pending"] == 2 and data["new"] == 0
    assert data["unresolved_tags"] == 1 and data["closed_active"] == 0
    b, ch4 = data["items"]
    assert b["ack_note"] == "ack" and b["close_note"] is None
    assert ch4["state"] == "unit" and ch4["last_state"] == "good"
    later = report(gateway, gateway.key, end, end+timedelta(minutes=1))
    assert later["new"] == 1 and later["closed_active"] == 1
    assert later["unresolved_tags"] == 2 and later["pending"] == 2
    assert report(gateway, gateway.key, end+timedelta(seconds=1))["closed_active"] == 1
    for key, t in [("bad", start), (gateway.key, end), (gateway.key, start.replace(tzinfo=None)),
                   (gateway.key, start-timedelta(days=1))]:
        with pytest.raises(ValueError):
            report(gateway, key, t, end)


def test_shift_requires_login():
    res = TestClient(app).get("/api/virtual-plant/monitor/shift",
                              params={"start": NOW.isoformat(), "revision": "f"*64})
    assert res.status_code == 403

def test_synthetic_drill_pauses_outlet_and_recovers(tmp_path):
    from pathlib import Path
    from research.station_demo import publish
    register = Path(__file__).resolve().parents[2]/"data/demo/gateway-outlet.json"
    (tmp_path/"register.json").write_bytes(register.read_bytes())
    gw = create(tmp_path)
    for i, expected in enumerate([{}, {"QG-01":"absent"}, {"GAS-01":"unit"},
                                  {"TG-01":"quality"}, {"TG-01":"quality"}, {}]):
        now = NOW + timedelta(seconds=i*15)
        publish(tmp_path, now, i, drill=True)
        gw.poll(now)
        view = gw.view("GAS-01", now)
        assert {p["tag"]:p["reason"] for p in view["points"] if p["reason"]!="good"} == expected
        assert (view["outlet"]["current"] is None) == bool(expected)
    assert len(view["events"]) == 6

def test_shift_includes_events_beyond_page_and_excludes_old_resolved(gateway):
    import sqlite3
    from app.data_ingestion.shift import report
    gateway.site = "示例站"
    now = datetime.now(timezone.utc)
    (gateway.folder/"latest.csv").write_text(HEADER+f"CH4,{now.isoformat()},100,ppm,GOOD\n","utf8")
    gateway.poll(now)
    old = (now-timedelta(hours=2)).isoformat()
    with sqlite3.connect(gateway.database) as db:
        def event(tag, state):
            return db.execute("INSERT INTO events(revision,tag,checked,state,evidence) VALUES(?,?,?,?,?)",
                              (gateway.key, tag, old, state, "{}")).lastrowid
        closed = event("CH4","unit")
        for action in ("ack", "close"):
            db.execute("INSERT INTO reviews VALUES(?,?,?,?,?)", (closed,action,"staff","done",old))
        for _ in range(60):
            event("CH4","good")
            event("CH4","quality")
        event("CH4","good")
    data = report(gateway, gateway.key, now-timedelta(hours=1))
    assert data["new"] == 1 and data["pending"] == 61
    assert data["unresolved_tags"] == 1
    assert len(data["items"]) == 61 and all(i["id"] != closed for i in data["items"])
