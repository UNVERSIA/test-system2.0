"""Smoke-test the installed synthetic server without starting a real station."""
import io
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from threading import Thread
from urllib.request import urlopen
import json

import uvicorn

root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root))
import station_demo

original=uvicorn.Server.run
passed=[]
drill = '--drill' in sys.argv[2:]


def probe(server):
    try:
        for _ in range(600):
            if server.started:
                break
            time.sleep(.1)
        assert server.started
        origin="http://127.0.0.1:8018"
        with urlopen(origin+"/api/access/status",timeout=10) as r:
            status=json.load(r)
        assert status==dict(required=True,release=json.loads((root/"bundle.json").read_text())["release"])
        with urlopen(origin+"/3d",timeout=10) as r:
            assert r.headers["X-Station-Release"]==status["release"]
        from app.main import app
        for _ in range(100):
            snapshot=app.state.monitor.view("GAS-01")
            if snapshot["status"]=="connected":
                break
            time.sleep(.1)
        if drill:
            observed = set()
            for _ in range(130):
                snapshot = app.state.monitor.view("GAS-01")
                assert snapshot["synthetic"]
                issues = {(p["tag"], p["reason"]) for p in snapshot["points"] if p["reason"] != "good"}
                if issues:
                    assert snapshot["outlet"]["current"] is None
                    observed.update(issues)
                elif len(observed) == 3:
                    assert snapshot["outlet"]["current"]["kg_ch4_h"] > 0
                    break
                time.sleep(1)
            else:
                raise AssertionError("Drill did not recover after three distinct faults")
            assert observed == {("QG-01","absent"), ("GAS-01","unit"), ("TG-01","quality")}
        else:
            assert snapshot["synthetic"] and snapshot["outlet"]["current"]["kg_ch4_h"]>0
        passed.append(True)
    finally:
        server.should_exit=True


def run(server):
    worker=Thread(target=probe,args=(server,),daemon=True)
    worker.start()
    original(server)
    worker.join()


if __name__=="__main__":
    uvicorn.Server.run=run
    (root/"work").mkdir(exist_ok=True)
    with redirect_stdout(io.StringIO()):
        station_demo.main(drill=drill)
    assert passed
    print("Drill verified: three faults and recovery" if drill else "Local demo verified: protected web UI and synthetic outlet")
