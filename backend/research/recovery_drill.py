"""Offline recovery drill. Each service run imports the app in a fresh process."""
import json
import os
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"backend"))
SITE = "恢复演练站"
BASE = "/api/virtual-plant/ingestion"
MONITOR = "/api/virtual-plant/monitor"


def stage(seed):
    from fastapi.testclient import TestClient
    from app.pilot import app
    from app import storage
    from app.data_ingestion.monitor import Collector
    assert storage.DATA == Path(os.environ["WATER_DATA_DIR"])
    with TestClient(app) as client:
        login = client.post("/api/access/login", json=dict(name="tester", password=os.environ["DRILL_LOGIN"]))
        client.headers.update({"Authorization":"Bearer "+login.json()["token"]})
        # Trigger exactly one gateway poll per run without relying on scheduler timing.
        collector = Collector(Path(os.environ["DRILL_FEED"]), storage.DATA/"processed/gateway/monitor.sqlite3",
                              {"odor_system":"除臭系统"}, SITE)
        collector.poll()
        app.state.monitor = collector
        if seed:
            src = ROOT/"data/demo/deidentified_outlet_series.csv"
            data = client.post(BASE+"/upload",files={"file":(src.name,src.read_bytes(),"text/csv")}).json()
            req = dict(import_id=data["import_id"])
            detection = client.post(BASE+"/detect",json=req).json()
            mapping = dict(**req, timestamp_column=detection["timestamp_column"],
                           mappings=detection["mappings"], mapping_name="drill")
            client.post(BASE+"/mapping",json=mapping).raise_for_status()
            client.post(BASE+"/standardize",json=dict(**req,site=SITE)).raise_for_status()
            client.post(BASE+"/replay/sessions",json=req).raise_for_status()
            client.post(BASE+"/replay/seek",json={"index":9}).raise_for_status()
            gateway = client.get(MONITOR).json()
            for action in ["ack","close"]:
                client.post(MONITOR+"/review",json=dict(event_id=gateway["events"][0]["id"],
                    revision=gateway["revision"],action=action,note="演练"+action)).raise_for_status()
        batch, = client.get(BASE+"/archive").json()["items"]
        query = dict(import_id=batch["import_id"],revision=batch["revision"],unit_id="odor_system",
                     location="A",max_gap_seconds=300,cadence_seconds=300,confirmed_dry_absolute=True)
        report = client.post(BASE+"/archive/gas-report",json=query).json()
        report.pop("generated_at")
        assert report["valid_points"] == 186 and report["covered_seconds"] == 54300
        assert report["source_classification"] == "DEIDENTIFIED_DEMO"
        if not seed:
            client.post(BASE+"/replay/sessions",json={"import_id":batch["import_id"],"resume":True}).raise_for_status()
        replay = client.get(BASE+"/replay/state").json()
        assert replay["timestamp"] == batch["bookmark"]["timestamp"]
        gateway = client.get(MONITOR, params={"tag":"GAS"}).json()
        event = gateway["events"][0]
        assert [r["action"] for r in event["reviews"]] == ["ack","close"]
        assert len(gateway["history"]) == 1
        factors = client.get("/api/factors")
        factors.raise_for_status()
        evidence = dict(report=report, timestamp=replay["timestamp"],units=replay["units"],
                        history=gateway["history"],event=event,factors=factors.json())
        Path(os.environ["DRILL_RESULT"]).write_text(json.dumps(evidence, sort_keys=True), "utf8")


def run():
    from app.access import Policy, enroll
    from app.recovery import initialize, create, validate, restore
    work = ROOT/"work"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work, prefix="restore-drill-") as folder:
        root = Path(folder)
        live, backup, recovered = (root/name for name in ["live","backup","recovered"])
        initialize(live, SITE)
        password = secrets.token_urlsafe(24)
        policy = root/"access.json"
        policy.write_text(Policy(site=SITE,users=[enroll("tester","admin",password)]).model_dump_json(),"utf8")
        feed = root/"feed"
        feed.mkdir()
        points = [dict(tag="GAS",name="甲烷",unit_id="odor_system",metric="ch4_concentration",
                       unit="ppm",max_age_s=3600)]
        (feed/"register.json").write_text(json.dumps(dict(site=SITE,synthetic=True,points=points)), "utf8")
        (feed/"latest.csv").write_text("tag,timestamp,value,unit,quality\nGAS,"+
            datetime.now(timezone.utc).isoformat()+",1200,ppm,BAD\n","utf8")
        def child(mode, path):
            result = root/(mode+".json")
            env = dict(os.environ,WATER_ACCESS_FILE=str(policy),WATER_DATA_DIR=str(path),
                       WATER_GATEWAY_DIR="",DRILL_FEED=str(feed),DRILL_LOGIN=password,DRILL_RESULT=str(result))
            subprocess.run([sys.executable,__file__,mode],cwd=ROOT,env=env,check=True)
            return json.loads(result.read_text("utf8"))
        before = child("seed", live)
        status = create(live,backup,SITE)
        manifest_hash = status.pop("manifest_sha256")
        validate(backup,SITE,manifest_hash)
        restore(backup,recovered,SITE,manifest_hash)
        after = child("read",recovered)
        assert before==after, [k for k in before if before[k]!=after[k]]
        return dict(**status, verified=list(before),kg_ch4=after["report"]["covered_kg_ch4"],
                    samples=len(after["report"]["samples"]), resume=after["timestamp"])


if __name__ == "__main__":
    if len(sys.argv)>1:
        stage(sys.argv[1]=="seed")
    else:
        print(json.dumps(run(),indent=2))
