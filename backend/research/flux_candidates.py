"""Exploratory comparisons on measured Irish on-site flux, never an outlet model."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor
from sklearn.linear_model import HuberRegressor, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .flux_benchmark import HASH, windows
from backend.app.data_ingestion.backtest import predict, score, high_values, SEED


def candidates(train, test, smooth):
    preds = predict(train, test)
    x = np.array([r[1] for r in train])
    y = np.array([r[2] for r in train])
    z = np.array([r[1] for r in test])
    last = z[:, 0]
    preds["median4"] = np.median(np.column_stack(
        [last, last[:, None] - np.cumsum(z[:, 1:4], axis=1)]), axis=1).tolist()
    preds["ses"] = [smooth[t] for t, _, _ in test]
    models = {
        "ridge": make_pipeline(StandardScaler(), Ridge(alpha=10)),
        "huber": make_pipeline(StandardScaler(), HuberRegressor(max_iter=500)),
        "extra": ExtraTreesRegressor(n_estimators=64, min_samples_leaf=5, random_state=SEED, n_jobs=1),
        "boost_mae": HistGradientBoostingRegressor(loss="absolute_error", max_iter=50,
            max_leaf_nodes=5, min_samples_leaf=10, early_stopping=False, random_state=SEED),
    }
    for name, model in models.items():
        preds[name] = np.maximum(0, model.fit(x, y).predict(z)).tolist()
    preds["equal"] = np.mean([preds[k] for k in ("rolling_mean","ses","ridge","residual_forest")],
                             axis=0).tolist()
    return preds


def evaluate(series, horizon):
    examples = windows(series, horizon)
    if len(examples) < 140:
        return {"windows":len(examples), "status":"insufficient"}
    step = timedelta(minutes=5)
    smooth = {}
    last = None
    for stamp, value in series:
        level = value if last is None or stamp-last != step else .3*value + .7*level
        smooth[stamp+horizon*step] = level
        last = stamp
    cuts = [len(examples)*p//100 for p in (35,50,65,80,100)]
    folds = []
    for a,b in zip(cuts,cuts[1:]):
        origin = examples[a][0]-horizon*step
        train = [r for r in examples[:a] if r[0]<=origin]
        test = [r for r in examples[a:b] if b==len(examples) or r[0]<=examples[b][0]-horizon*step]
        if b == len(examples):
            chosen = min(folds[0]["metrics"],key=lambda k:sum(
                f["metrics"][k]["mae"]*f["n"] for f in folds))
        predictions = candidates(train, test, smooth)
        truth = [r[2] for r in test]
        folds.append(dict(n=len(test),train=len(train), train_end=train[-1][0].isoformat(),
                          first_origin=origin.isoformat(),
                          metrics={k:score(truth, v) for k,v in predictions.items()}))
    return dict(windows=len(examples),status="exploratory", selected=chosen,
                validation=folds[:-1],final=folds[-1], high=high_values(train,truth,predictions))


def run(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=HASH:
        raise ValueError("Expected Knappe et al. v1 flux_data.csv")
    series = defaultdict(list)
    with path.open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            if tuple(row[k] for k in ("type","gas","module","location","unit")) == (
                    "continuous","ch4","ST","Chamber 2","umol.m2s"):
                stamp = datetime.fromisoformat(row["datetime"].replace("Z","+00:00"))
                series[row["site"]].append((stamp,float(row["flux"])))
    with threadpool_limits(limits=1):
        return dict(source="https://doi.org/10.17632/s6jmnhmyzf.1",sha256=HASH,seed=SEED,
                    sklearn=sklearn.__version__, unit="umol.m2s",
                    sites={site:{str(h*5):evaluate(sorted(data),h) for h in (1,3,6)}
                           for site,data in sorted(series.items())})


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(json.dumps(run(Path(sys.argv[1])),indent=2,allow_nan=False)+"\n","utf8")
