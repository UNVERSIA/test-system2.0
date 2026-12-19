"""Local demonstration only. Never use an existing station or feed."""
import json
import math
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"backend"))


def publish(folder, stamp, i, drill=False):
    ppm = 2700 if i%9==6 else round(1800+150*math.sin(i))
    readings=[("GAS-01",ppm,"ppm"),("QG-01",900+5*(i%7),"m3/h"),
              ("TG-01",21,"°C"),("PG-01",101325,"Pa")]
    rows=["tag,timestamp,value,unit,quality"]
    for tag,value,unit in readings:
        quality = "GOOD"
        if drill:
            phase = i % 6
            if phase == 1 and tag == "QG-01":
                continue
            if phase == 2 and tag == "GAS-01":
                value, unit = ppm / 10000, "%"
            if phase in (3, 4) and tag == "TG-01":
                quality = "MAINTENANCE"
        rows.append(f"{tag},{stamp.isoformat()},{value},{unit},{quality}")
    tmp=folder/"feed.tmp"
    tmp.write_text("\n".join(rows),"utf8")
    tmp.replace(folder/"latest.csv")


def main(drill=False):
    import uvicorn

    # Never reuse operator settings or real station data.
    for key in list(os.environ):
        if key.startswith(("WATER_","COZE_")):
            del os.environ[key]
    from app.access import Policy,enroll
    from app.recovery import initialize
    site="寻清问碳 · 本机演示"
    with tempfile.TemporaryDirectory(dir=ROOT/"work",prefix="demo-") as tmp:
        folder=Path(tmp)
        password=secrets.token_hex(8)
        staff=folder/"accounts.json"
        staff.write_text(Policy(site=site,users=[enroll("demo","admin",password)]).model_dump_json(),"utf8")
        register=json.loads((ROOT/"demo-outlet.json").read_text("utf8"))
        if register["synthetic"] is not True:
            raise RuntimeError("Synthetic input required")
        register["site"]=site
        register["outlets"][0]["shadow_cadence_s"]=15
        register["points"][0]["change_limit"]=0.05
        (folder/"register.json").write_text(json.dumps(register),"utf8")
        initialize(folder/"data",site)
        os.environ.update(WATER_DATA_DIR=str(folder/"data"),WATER_ACCESS_FILE=str(staff),
                          WATER_GATEWAY_DIR=str(folder))
        from app.station import app
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8018,access_log=False))
        def tick():
            i=-1
            sequence=0
            while not stop.is_set():
                current=int(time.time())//15
                if current!=i:
                    publish(folder,datetime.fromtimestamp(current*15,timezone.utc),sequence if drill else current,drill)
                    sequence+=1
                    i=current
                stop.wait(.5)
        stop=threading.Event()
        worker=threading.Thread(target=tick,daemon=True)
        worker.start()
        print("DEMO ONLY | http://127.0.0.1:8018/3d | Ctrl+C to stop",flush=True)
        print("User: demo   Password:",password,flush=True)
        try:
            server.run()
        finally:
            stop.set()
            worker.join()
            from app.main import factor_db
            factor_db._close_connection()
            import gc
            gc.collect()


if __name__=="__main__":
    main("--drill" in sys.argv[1:])
