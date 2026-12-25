"""Reproducible seven-day synthetic gateway fixture for the period review UI."""
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.encoders import jsonable_encoder

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"backend"))
from app.data_ingestion import monitor, shadow, shadow_period


def simulate(folder):
    register = json.loads((ROOT/"data/demo/gateway-outlet.json").read_text("utf8"))
    assert register["synthetic"] is True
    register["outlets"][0]["shadow_cadence_s"]=3600
    (folder/"register.json").write_text(json.dumps(register),"utf8")
    gw=monitor.Collector(folder,folder/"week.db",{"odor_system":"除臭系统"})
    origin = datetime(2026,11,30,15,tzinfo=timezone.utc)
    for i in range(169):
        if i in {51,120,121}:
            continue
        stamp=origin+timedelta(hours=i)
        ppm=round(1950+160*math.sin(i/4)+60*math.sin(i/11))
        meter=[(ppm,"ppm"),(850+i%18*4,"m3/h"),(20,"°C"),(101325,"Pa")]
        lines=["tag,timestamp,value,unit,quality"]
        for p,(v,u) in zip(register["points"],meter):
            quality="BAD" if i==97 and u=="ppm" else "GOOD"
            lines.append(f"{p['tag']},{stamp.isoformat()},{v},{u},{quality}")
        (folder/"latest.csv").write_text("\n".join(lines),"utf8")
        checked=stamp+timedelta(seconds=2+i%7)
        gw.poll(checked)
        assert not gw.error
        shadow.issue(gw,lambda:checked+timedelta(seconds=1))
    view=gw.view("GAS-01",checked)
    report=shadow_period.report(gw,shadow_period.Query(tag="GAS-01",revision=gw.key,
                                start="2026-12-01",end="2026-12-07"))
    assert report["total"]["due"]==168 and report["total"]["eligible"]>100
    for key in ("due","issued","unissued","pending","scored","invalid","missing","off_grid"):
        assert report["total"][key]==view["outlet"]["shadow"]["coverage"][key]
        assert report["total"][key]==sum(day[key] for day in report["days"])
    assert report["total"]["missing"]==2 and report["total"]["invalid"]==1
    review = shadow_period.report(gw,shadow_period.Query(**{**report["query"],"high_kg_ch4_h":1.2}))
    high = review["total"]["high"]
    assert high["observed_high"] > 0
    for m in high["methods"].values():
        assert high["observed_high"] == high["unissued_high"] + sum(m[k] for k in ("hit","below","late","unavailable"))
    return {"snapshot":jsonable_encoder(view),"report":report,"review":review}


if __name__=="__main__":
    work=ROOT/"work"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work) as tmp:
        result=simulate(Path(tmp))
        (work/"shadow-week.json").write_text(json.dumps(result),"utf8")
        print(json.dumps(result["report"]["total"]))
