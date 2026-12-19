"""Research only. Sun, Chu, Zenodo 18043683 v1 (CC BY 4.0)."""
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median, mean

import openpyxl
from sklearn.ensemble import RandomForestRegressor

SHA = "036b9b178f191668a03489236401fdd74a36b29c4f724f31f634b51bf791af01"
HEADER = ("Site", "City", "Date(yyyymmdd)", "EF (kg CH4/kg COD)", "Process")


def group(sheet):
    if next(sheet.values) != HEADER:
        raise ValueError("unexpected columns")
    anchors = {}
    for span in sheet.merged_cells.ranges:
        if span.max_col != 1 or span.min_row < 2:
            raise ValueError("unexpected merge")
        for i in range(span.min_row + 1, span.max_row + 1):
            anchors[i] = sheet.cell(span.min_row, 1).value
    days = defaultdict(lambda: defaultdict(list))
    labels = {}
    for i, (site, city, date, ef, process) in enumerate(sheet.iter_rows(
            min_row=2, values_only=True), 2):
        site = anchors.get(i, site)
        if not all(isinstance(x, str) and x.strip() for x in (site, city, process)):
            raise ValueError(f"missing label at {i}")
        if labels.setdefault(site, (city, process)) != (city, process):
            raise ValueError(f"inconsistent metadata at {i}")
        if type(ef) not in (float, int) or not math.isfinite(ef) or ef < 0:
            raise ValueError(f"invalid EF at {i}")
        day = datetime.strptime(str(date), "%Y%m%d").date()
        days[site][day].append(ef)
    return [(site, *labels[site], [median(series[d]) for d in sorted(series)])
            for site, series in sorted(days.items())]


def predict(rows, held):
    train = [(p, y) for _, c, p, y in rows if c != held]
    pooled = median(y for p, y in train)
    levels = sorted({p for p, y in train})
    centers = {k: median(y for p, y in train if p == k) for k in levels}

    def encode(p):
        return [int(p == k) for k in levels]

    model = RandomForestRegressor(n_estimators=128, min_samples_leaf=3,
                                  criterion="absolute_error", random_state=2026, n_jobs=1)
    model.fit([encode(p) for p, y in train], [y for p, y in train])
    forest = dict(zip(levels, model.predict([encode(k) for k in levels])))
    return {s: (pooled, centers.get(p, pooled), float(forest.get(p, pooled)), p not in levels)
            for s, c, p, _ in rows if c == held}


def metrics(errors):
    return {name: {"mae": mean(map(abs, arr)), "bias": mean(arr),
                   "rmse": math.sqrt(mean(e**2 for e in arr))}
            for name, arr in zip(("pooled", "process", "forest"), zip(*errors))}


def evaluate(sites, reduce):
    rows = [(s, c, p, reduce(series)) for s, c, p, series in sites]
    folds = {}
    total = []
    for city in sorted({r[1] for r in rows}):
        preds = predict(rows, city)
        errors = [[v - y for v in preds[s][:3]] for s, c, p, y in rows if c == city]
        total.extend(errors)
        folds[city] = dict(n=len(errors), unseen=sum(v[3] for v in preds.values()),
                           **metrics(errors))
    overall = metrics(total)
    return dict(folds=folds, plant_weighted=overall,
                city_equal_mae={k: mean(f[k]["mae"] for f in folds.values()) for k in overall})


def report(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("expected Zenodo 18043683 v1 workbook")
    sheet = openpyxl.load_workbook(path)["Sheet1"]
    sites = group(sheet)
    repeats = [(c, vals) for _, c, _, vals in sites if len(vals) > 1]
    return dict(source="https://doi.org/10.5281/zenodo.18043683", author="Sun, Chu",
                license="CC BY 4.0", sha256=SHA, units="kg CH4/kg COD removed",
                rows=sheet.max_row - 1, sites=len(sites), site_days=sum(len(s[-1]) for s in sites),
                repeat_sites=len(repeats), repeat_cities=sorted({c for c, _ in repeats}),
                first_vs_later_median_mae=mean(abs(x[0]-median(x[1:])) for _, x in repeats),
                median_days=evaluate(sites, median), first_day=evaluate(sites, lambda x: x[0]))


if __name__ == "__main__":
    result = report(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", "utf8")
