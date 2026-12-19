"""Historical one-step forecast evaluation. No models or uploaded data leave this process."""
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


def high_values(train, actual, estimates):
    """Strictly above nearest-rank training P90. No test values set the cutoff."""
    threshold = sorted(y for _, _, y in train)[(9*len(train)-1)//10]
    counts = {}
    for name, predicted in estimates.items():
        hits = sum(y > threshold and p > threshold for y, p in zip(actual, predicted))
        missed = sum(y > threshold and p <= threshold for y, p in zip(actual, predicted))
        false = sum(y <= threshold and p > threshold for y, p in zip(actual, predicted))
        counts[name] = dict(hits=hits, missed=missed, false_positives=false,
                            recall=hits/(hits+missed) if hits+missed else None)
    return {"threshold":threshold, "actual_count":sum(y > threshold for y in actual), "counts":counts}


def evaluate(samples, cadence):
    examples = []
    for i in range(4, len(samples)):
        # Each of four incoming intervals must be eligible and exactly one step.
        if all(row["included"] and row["seconds"] == cadence for row in samples[i-3:i+1]):
            examples.append((samples[i]["timestamp"], features(samples[i-4:i]), samples[i]["kg_ch4_h"]))
    result = {"cadence_seconds": cadence, "windows": len(examples),
              "status": "insufficient", "target": "出口甲烷质量流率估算值 kg CH₄/h"}
    if len(examples) < 60:
        return {**result, "reason": "至少需要 60 个连续等间隔五点窗口，缺测或断档不拼接"}
    # A single time-ordered holdout. Future observations may become lagged
    # inputs only after they have actually been observed.
    import sklearn

    split = len(examples) * 7 // 10
    train, test = examples[:split], examples[split:]
    actual = [y for _, _, y in test]
    estimates = predict(train, test)
    metrics = {name: score(actual, values) for name, values in estimates.items()}
    reference = min(metrics[key]["mae"] for key in ("persistence", "rolling_mean"))
    return {**result, "status": "evaluated", "seed": SEED, "sklearn": sklearn.__version__,
            "train_count": len(train), "test_count": len(test), "train_end": train[-1][0],
            "test_start": test[0][0], "test_end": test[-1][0], "features": FEATURES,
            "metrics": metrics, "relative_features": FEATURES[:5],
            "high_values": high_values(train, actual, estimates),
            "relative_better": metrics["relative_forest"]["mae"] < reference,
            "better_than_both": metrics["residual_forest"]["mae"] < reference,
            "predictions": [{"timestamp": ts, "actual": actual[i],
                            **{name: values[i] for name, values in estimates.items()}}
                            for i, (ts, _, _) in enumerate(test)]}
