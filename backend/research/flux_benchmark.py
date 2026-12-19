"""Independent flux-only ablation on Knappe et al., DOI 10.17632/s6jmnhmyzf.1."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import sklearn
from backend.app.data_ingestion.backtest import predict, score, SEED, rolling_validation

from backend.app.data_ingestion.horizons import assess as screen, STEPS

HASH = "611f7c6fefdbbb5f8d472da5ba27bb5e0b2d24dd834e191bf008c840619bdfab"


def windows(series, horizon=1):
    examples = []
    for i in range(3+horizon, len(series)):
        segment = series[i-3-horizon:i+1]
        if any(right[0]-left[0] != timedelta(minutes=5) for left, right in zip(segment, segment[1:])):
            continue
        a, b, c, d = [row[1] for row in segment[:4]]
        target = segment[-1][1]
        examples.append((segment[-1][0], [d, d-c, c-b, b-a, (a+b+c+d)/4], target))
    return examples


def assess(train, test):
    estimates = predict(train, test)
    actual = [y for _, _, y in test]
    return {"train": len(train), "test":len(test),
            "train_end": train[-1][0].isoformat(), "test_start": test[0][0].isoformat(),
            "test_end": test[-1][0].isoformat(),
            "metrics": {k:score(actual, predicted) for k,predicted in estimates.items()}}


def run(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASH:
        raise ValueError("Expected unmodified flux_data.csv from version 1")
    measurements = defaultdict(list)
    with path.open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            if (row["type"],row["gas"],row["module"],row["location"],row["unit"]) != (
                    "continuous","ch4","ST","Chamber 2","umol.m2s"):
                continue
            time = datetime.fromisoformat(row["datetime"].replace("Z","+00:00"))
            measurements[row["site"]].append((time,float(row["flux"])))
    result = {"doi":"10.17632/s6jmnhmyzf.1","sha256":HASH,"sklearn":sklearn.__version__,
              "seed":SEED,"unit":"umol.m2s","step_minutes":5,"sites":{}}
    examples = {site:windows(sorted(series)) for site,series in measurements.items()}
    for site, ordered in sorted(examples.items()):
        cut = len(ordered)*7//10
        other = next(key for key in examples if key != site)
        result["sites"][site] = {
            "measurements":len(measurements[site]),
            "direct_horizon_v1":[screen(windows(sorted(measurements[site]),h),300,h,details=False) for h in STEPS], "windows":len(ordered),
            "rolling":rolling_validation([(ts.isoformat(),x,y) for ts,x,y in ordered],include_rows=False),
            "time_holdout":assess(ordered[:cut],ordered[cut:]),
            "spatial_only_train_site":other,
            "spatial_only":assess(examples[other],ordered),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv",type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.csv),indent=2,allow_nan=False,default=datetime.isoformat))
