"""Post-gap ablation on measured ST chamber flux. No outlet-rate conversion."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys

from .flux_benchmark import HASH

STEP = timedelta(minutes=5)


def estimates(segment, memory):
    """No feature crosses a gap. Memory consists of completed one-step pairs."""
    x = segment[-1]
    delta = [b-a for a,b in zip(segment,segment[1:])]
    trend = sum(delta)/len(delta) if delta and (min(delta)>0 or max(delta)<0) else 0.
    # Match by latest flux only. Fit on strictly earlier completed transitions.
    near = sorted(memory, key=lambda row: abs(row[0]-x))[:9]
    shift = median(b-a for a,b in near) if len(near)==9 else 0.
    return dict(persistence=x, damped=max(0.,x+.5*trend), neighbors=max(0.,x+shift))


def replay(data):
    if len(data)<10 or any(b[0]<=a[0] for a,b in zip(data,data[1:])):
        raise ValueError("Need distinct ordered measurements")
    cut = len(data)*2//5
    line = sorted(v for _,v in data[:cut])[ceil(cut*.9)-1]
    memory, segment, cases = [], [], []
    gap = None
    for i,(stamp,y) in enumerate(data):
        if i and stamp-data[i-1][0]!=STEP:
            segment.clear()
            gap = stamp
        if segment:
            if i>=cut and gap is not None and len(segment)<=3:
                cases.append(dict(target=stamp.isoformat(), recovered=gap.isoformat(),
                                  history=len(segment), previous=segment[-1],
                                  estimates=estimates(segment,memory), actual=y))
            memory.append((segment[-1],y))
        segment.append(y)

    low = [c for c in cases if c["previous"]<line]
    rises = sum(c["actual"]>=line for c in low)
    metrics = {}
    for name in ("persistence","damped","neighbors"):
        errors = [abs(c["estimates"][name]-c["actual"]) for c in cases]
        alerts = [c for c in low if c["estimates"][name]>=line]
        hits = sum(c["actual"]>=line for c in alerts)
        metrics[name] = dict(mae=sum(errors)/len(errors) if errors else None,
                             hits=hits, missed=rises-hits, false_positive=len(alerts)-hits)
    return dict(calibration_end=data[cut-1][0].isoformat(),line=line, cases=len(cases),
                gaps=len({c["recovered"] for c in cases}), rises=rises, stayed_low=len(low)-rises,
                by_history=[sum(c["history"]==i for c in cases) for i in (1,2,3)],metrics=metrics)


def run(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=HASH:
        raise ValueError("Expected original flux_data.csv")
    sites = defaultdict(list)
    with path.open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if tuple(r[k] for k in ("type","gas","module","location","unit")) == (
                    "continuous","ch4","ST","Chamber 2","umol.m2s"):
                sites[r["site"]].append((datetime.fromisoformat(r["datetime"].replace("Z","+00:00")),float(r["flux"])))
    return dict(source="https://doi.org/10.17632/s6jmnhmyzf.1",sha256=HASH,unit="umol.m2s",
                protocol="post-gap-v1",sites={s:replay(sorted(v)) for s,v in sorted(sites.items())})


if __name__=="__main__":
    Path(sys.argv[2]).write_text(json.dumps(run(Path(sys.argv[1])),indent=2,allow_nan=False)+"\n","utf8")
