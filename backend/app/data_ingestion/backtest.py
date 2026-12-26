"""Historical one-step forecast evaluation. No models or uploaded data leave this process."""
from datetime import timedelta
from math import sqrt
from statistics import mean

FEATURES = ["rate", "delta_1", "delta_2", "delta_3", "mean_4",
            "ch4_pct", "ch4_delta", "flow", "flow_delta", "temperature", "pressure"]
SEED = 2026


def features(window):
    """The target frame must never be part of this four-observation window."""
    a, b, c, d = [row["kg_ch4_h"] for row in window]
    prev, now = window[-2]["inputs"], window[-1]["inputs"]
    return [d, d-c, c-b, b-a, (a+b+c+d)/4,
            now["ch4_concentration"], now["ch4_concentration"]-prev["ch4_concentration"],
            now["gas_flow"], now["gas_flow"]-prev["gas_flow"],
            now["gas_temperature"], now["gas_pressure"]]


def score(actual, predicted):
    errors = [p-y for p, y in zip(predicted, actual)]
    return {"mae": mean(abs(e) for e in errors),
            "rmse": sqrt(mean(e*e for e in errors)), "bias": mean(errors)}


def predict(train, test):
    """First five features are the last rate, three differences and the four-point mean."""
    from sklearn.ensemble import RandomForestRegressor

    model = RandomForestRegressor(n_estimators=64, max_depth=7, min_samples_leaf=3,
                                  random_state=SEED, n_jobs=1)
    model.fit([x for _, x, _ in train], [target-x[0] for _, x, target in train])
    residual = model.predict([x for _, x, _ in test])
    # Experimental transfer variant: remove the local scale without looking
    # ahead. Only the first five lag features share the response unit.
    def scale(x):
        return max(abs(x[0]), abs(x[4]), 1e-12)

    def relative(x):
        return [v/scale(x) for v in x[:5]]

    model.fit([relative(x) for _, x, _ in train],
              [(target-x[0])/scale(x) for _, x, target in train])
    relative_change = model.predict([relative(x) for _, x, _ in test])
    return {
        "persistence": [x[0] for _, x, _ in test],
        "rolling_mean": [x[4] for _, x, _ in test],
        "residual_forest": [max(0.0, x[0]+float(change)) for (_, x, _), change in zip(test, residual)],
        "relative_forest": [max(0.0, x[0]+scale(x)*float(change))
                            for (_, x, _), change in zip(test, relative_change)],
    }


def training_p90(train):
    return sorted(y for _, _, y in train)[(9*len(train)-1)//10]


def high_values(train, actual, estimates):
    """Strictly above nearest-rank training P90. No test values set the cutoff."""
    threshold = training_p90(train)
    counts = {}
    for name, predicted in estimates.items():
        hits = sum(y > threshold and p > threshold for y, p in zip(actual, predicted))
        missed = sum(y > threshold and p <= threshold for y, p in zip(actual, predicted))
        false = sum(y <= threshold and p > threshold for y, p in zip(actual, predicted))
        counts[name] = dict(hits=hits, missed=missed, false_positives=false,
                            recall=hits/(hits+missed) if hits+missed else None)
    return {"threshold":threshold, "actual_count":sum(y > threshold for y in actual), "counts":counts}


def _asof_blocks(blocks, arrivals, step):
    """Fix block boundaries before removing unusable inputs and unavailable labels."""
    kept, audit = [], []
    for index, block in enumerate(blocks):
        cutoff = blocks[index+1][0][0] - step if index+1 < len(blocks) else None
        rows = []
        expired = labels = 0
        for row in block:
            target = row[0]
            ready, observed = arrivals[target]
            if ready >= target:
                expired += 1
            elif cutoff is not None and observed > cutoff:
                labels += 1
            else:
                rows.append(row)
        kept.append(rows)
        audit.append(dict(candidates=len(block), retained=len(rows), expired=expired,
                          unavailable_labels=labels, cutoff=cutoff,
                          last_observed=max((arrivals[r[0]][1] for r in rows), default=None),
                          min_lead_s=min(((r[0]-arrivals[r[0]][0]).total_seconds() for r in rows),
                                         default=None)))
    return kept, dict(protocol="first-seen-v1", blocks=audit,
                      expired=sum(r["expired"] for r in audit),
                      unavailable_labels=sum(r["unavailable_labels"] for r in audit))


def rolling_validation(examples, *, include_rows=True, arrivals=None, step=None):
    """Expanding fit, separate selection/calibration, then disjoint test targets.

    Only nonnegative targets. Equal spacing is checked within each lag window
    upstream. Fold sizes refer to eligible examples, not elapsed wall time.
    """
    n = len(examples)
    result = dict(protocol="expanding-3-v1", nominal=0.90, minimum=140)
    if n < result["minimum"]:
        return {**result, "status":"insufficient", "reason":"三轮验证至少需要 140 个合格窗口"}
    if any(left[0] >= right[0] for left, right in zip(examples, examples[1:])):
        raise ValueError("滚动验证需要严格递增的目标时间")
    if any(y < 0 for _, _, y in examples):
        raise ValueError("该区间方法仅支持非负目标")

    folds, truth, pooled = [], [], {}
    hits = missed = false = covered = 0
    upper_hits = upper_false = 0
    widths = []
    for k in range(3):
        a,b,c,d = (n*(pct+15*k)//100 for pct in (30,40,55,70))
        train, selection, calibration, test = (examples[:a], examples[a:b],
                                               examples[b:c], examples[c:d])
        timing = None
        if arrivals is not None:
            (train, selection, calibration, test), timing = _asof_blocks(
                [train, selection, calibration, test], arrivals, step)
            if len(train) < 30 or not selection or len(calibration) < 9 or not test:
                return dict(result, status="insufficient", timing=timing, failed_fold=k+1,
                            reason=f"第 {k+1} 轮按首读时间隔离后样本不足")
        # Both forests fit exclusively on the prefix. All three subsequent
        # blocks use that same frozen fit and only observed lags.
        forecasts = predict(train, selection + calibration + test)
        selection_end = len(selection)
        calibration_end = selection_end + len(calibration)
        selection_mae = {key:score([y for _,_,y in selection], values[:selection_end])["mae"]
                         for key,values in forecasts.items()}
        selected = min(selection_mae, key=selection_mae.get)
        errors = sorted(abs(y-p) for (_,_,y),p in zip(calibration,forecasts[selected][selection_end:calibration_end]))
        rank = (9*(len(errors)+1)+9)//10
        radius = errors[rank-1]
        values = {name:preds[calibration_end:] for name,preds in forecasts.items()}
        values["selected"] = values[selected]
        actual = [y for _,_,y in test]
        high = high_values(train, actual, values)
        for key,preds in values.items():
            pooled.setdefault(key,[]).extend(preds)
        truth.extend(actual)
        counts = high["counts"]["selected"]
        hits += counts["hits"]
        missed += counts["missed"]
        false += counts["false_positives"]
        rows = []
        for i,(stamp,_,y) in enumerate(test):
            p = values["selected"][i]
            lower, upper = max(0.,p-radius), p+radius
            rows.append(dict(timestamp=stamp,actual=y,lower=lower,upper=upper,
                             **{name:preds[i] for name,preds in values.items()}))
        # Sensitivity check only. A wide interval may flag nearly every point.
        upper_check = high_values(train, actual, {"upper":[row["upper"] for row in rows]})["counts"]["upper"]
        upper_hits += upper_check["hits"]
        upper_false += upper_check["false_positives"]
        inside = sum(row["lower"]<=row["actual"]<=row["upper"] for row in rows)
        covered += inside
        widths.extend(row["upper"]-row["lower"] for row in rows)
        fold = dict(train_count=len(train),selection_count=len(selection),calibration_count=len(calibration),test_count=len(test),
                    train_end=train[-1][0],selection_end=selection[-1][0],calibration_end=calibration[-1][0],
                    test_start=test[0][0],test_end=test[-1][0],selection_mae=selection_mae,
                    selected=selected,rank=rank,radius=radius,covered=inside,coverage=inside/len(test),
                    high_values=high,upper_check=upper_check,metrics={name:score(actual,preds) for name,preds in values.items()})
        if timing:
            fold["timing"] = timing
        if include_rows:
            fold["predictions"]=rows
        folds.append(fold)
    return {**result, "status":"evaluated", "folds":folds, "test_count":len(truth),
            "metrics":{name:score(truth,preds) for name,preds in pooled.items()},
            "coverage":covered/len(truth), "covered":covered, "mean_width":mean(widths),
            "upper_check":{"hits":upper_hits, "missed":hits+missed-upper_hits,
                           "false_positives":upper_false,
                           "recall":upper_hits/(hits+missed) if hits+missed else None},
            "hits":hits, "missed":missed, "false_positives":false,
            "recall":hits/(hits+missed) if hits+missed else None}


def evaluate(samples, cadence):
    examples = []
    arrivals = {} if any("ready_at" in r for r in samples) else None
    step = timedelta(seconds=cadence)
    for i in range(4, len(samples)):
        # Each of four incoming intervals must be eligible and exactly one step.
        if all(row["included"] and row["seconds"] == cadence for row in samples[i-3:i+1]):
            if arrivals is not None:
                window = samples[i-4:i+1]
                if all(r.get("ready_at") and r["ready_at"] >= r["timestamp"] for r in window):
                    arrivals[samples[i]["timestamp"]] = (max(r["ready_at"] for r in window[:-1]),
                                                         window[-1]["ready_at"])
            examples.append((samples[i]["timestamp"], features(samples[i-4:i]), samples[i]["kg_ch4_h"]))
    result = {"cadence_seconds": cadence, "windows": len(examples),
              "status": "insufficient", "target": "出口甲烷质量流率估算值 kg CH₄/h"}
    if arrivals is not None and len(arrivals) != len(examples):
        return dict(result, reason="有效窗口缺少首读时间或首读早于采样，暂停单步回测")
    if len(examples) < 60:
        return {**result, "reason": "至少需要 60 个连续等间隔五点窗口，缺测或断档不拼接"}
    # A single time-ordered holdout. Future observations may become lagged
    # inputs only after they have actually been observed.
    import sklearn

    split = len(examples) * 7 // 10
    train, test = examples[:split], examples[split:]
    if arrivals is not None:
        (train, test), result["timing"] = _asof_blocks([train, test], arrivals, step)
        if len(train) < 30 or not test or len(train) + len(test) < 60:
            return dict(result, reason="按首读时间隔离后单步回测样本不足")
    actual = [y for _, _, y in test]
    estimates = predict(train, test)
    metrics = {name: score(actual, values) for name, values in estimates.items()}
    reference = min(metrics[key]["mae"] for key in ("persistence", "rolling_mean"))
    return {**result, "status": "evaluated", "seed": SEED, "sklearn": sklearn.__version__,
            "train_count": len(train), "test_count": len(test), "train_end": train[-1][0],
            "test_start": test[0][0], "test_end": test[-1][0], "features": FEATURES,
            "metrics": metrics, "rolling": rolling_validation(examples, arrivals=arrivals, step=step), "relative_features": FEATURES[:5],
            "high_values": high_values(train, actual, estimates),
            "relative_better": metrics["relative_forest"]["mae"] < reference,
            "better_than_both": metrics["residual_forest"]["mae"] < reference,
            "predictions": [{"timestamp": ts, "actual": actual[i],
                            **{name: values[i] for name, values in estimates.items()}}
                            for i, (ts, _, _) in enumerate(test)]}
