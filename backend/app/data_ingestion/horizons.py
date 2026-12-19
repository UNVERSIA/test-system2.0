"""Direct, non-recursive outlet forecasts with time-ordered method screening."""
from datetime import timedelta
from math import ceil
from .risk import risk_review
from .events import evaluate_events
from .backtest import features, predict, score, high_values

BASE = ("persistence", "rolling_mean")
AI = ("residual_forest", "relative_forest")
STEPS = (1, 3, 6)


def origin(row, step):
    return row[0] - step


def assess(examples, cadence, horizon, future=None, *, details=True, arrivals=None):
    """Each example is (target timestamp, features available at origin, target)."""
    n = len(examples)
    step = timedelta(seconds=cadence*horizon)
    result = dict(steps=horizon, seconds=cadence*horizon, windows=n, status="insufficient")
    if n < 140:
        return dict(result, reason="至少需要 140 个合格窗口")
    if any(a[0] >= b[0] for a,b in zip(examples, examples[1:])) or any(y < 0 for _,_,y in examples):
        raise ValueError("要求目标时刻递增且目标非负")
    issued_at = {t:a[0] for t,a in arrivals.items()} if arrivals else None

    def available(row, cutoff):
        if arrivals is None:
            return row[0] <= cutoff
        inputs, label = arrivals[row[0]]
        return max(inputs, label) <= cutoff

    cuts = [n*p//100 for p in (35,50,65,80,100)]
    folds = []
    for a,b in zip(cuts,cuts[1:]):
        test = examples[a:b]
        first_origin = origin(test[0], step)
        # Before the final block, exclude validation targets still in the future
        # at the first locked evaluation origin. Purge every fitting boundary too.
        if b < n:
            test = [row for row in test if available(row, origin(examples[b],step))
                    and (issued_at is None or issued_at[row[0]] < row[0])]
        train = [row for row in examples[:a] if available(row, first_origin)]
        if not test or len(train)<30:
            return dict(result,reason="隔离预测提前量后样本不足")
        if b == n:
            wins = {key:sum(f["metrics"][key]["mae"] <
                    min(f["metrics"][k]["mae"] for k in BASE) for f in folds) for key in AI}
            candidates = [key for key in AI if wins[key]==3] or list(BASE)
            chosen = min(candidates, key=lambda k:sum(f["metrics"][k]["mae"]*f["count"] for f in folds))
        # All fitted models remain unchanged through the final block and projection.
        predictions = predict(train, test + ([future] if b==n and future else []))
        forecasts = {k:v[:len(test)] for k,v in predictions.items()}
        actual = [y for _,_,y in test]
        metrics = {k:score(actual,v) for k,v in forecasts.items()}
        record = dict(train_count=len(train),train_end=train[-1][0],first_origin=first_origin,
                      test_start=test[0][0],test_end=test[-1][0],count=len(test),metrics=metrics)
        if arrivals:
            record["train_ready"] = max(max(arrivals[r[0]]) for r in train)
            record["test_ready"] = max(max(arrivals[r[0]]) for r in test)
        record["risk"] = risk_review(train, test, cadence, step, details and b == n, issued_at=issued_at)
        if b < n:
            folds.append(record)
    errors = sorted(abs(p-y) for p,y in zip(forecasts[chosen],actual))
    radius = errors[ceil(.90*(len(errors)+1))-1]
    record["high_values"] = high_values(train,actual,forecasts)
    record["events"] = evaluate_events(test, forecasts, record["high_values"]["threshold"],
                                       cadence, step, chosen, details, issued_at=issued_at)
    if details:
        record["predictions"] = [dict(timestamp=t,origin=t-step,actual=y,
                                      **{k:v[i] for k,v in forecasts.items()})
                                 for i,(t,_,y) in enumerate(test)]
    if arrivals:
        leads = [(t-issued_at[t]).total_seconds() for t, _, _ in test]
        timely = [i for i,v in enumerate(leads) if v > 0]
        if details:
            for r, lead in zip(record["predictions"], leads):
                r.update(ready_at=issued_at[r["timestamp"]], remaining_s=lead)
        record["timing"] = dict(timely=len(timely), expired=len(test)-len(timely),
            min_remaining_s=min(leads), mean_remaining_s=sum(leads)/len(leads),
            timely_metrics={k:score([actual[i] for i in timely], [v[i] for i in timely])
                            for k,v in forecasts.items()} if timely else None)
    threshold = min(metrics[k]["mae"] for k in BASE)
    result.update(status="evaluated",folds=folds,wins=wins,chosen=chosen,
                  final=record,beat_both=metrics[chosen]["mae"]<threshold,
                  reference_mae=threshold, radius=radius)
    if future:
        target,x,_ = future
        if origin(future,step)<examples[-1][0]:
            raise ValueError("预测起点早于已有目标")
        value = predictions[chosen][-1]
        result["projection"] = dict(origin=target-step,target=target,value=value,
                                    last=x[0],lower=max(0.,value-radius),upper=value+radius)
    return result


def identity(row):
    return tuple(sorted((s["tag"],s["point"] or "",s["equipment"] or "") for s in row["sources"]))


def outlook(samples,cadence,end):
    """Use only the final point configuration. A broken tail cannot be projected."""
    result = dict(protocol="direct-horizon-v1",origin=samples[-1]["timestamp"],items=[])
    if samples[-1]["issues"] or samples[-1]["timestamp"] != end:
        return dict(result,reason="窗口尾端缺少完整同步测量，暂停外推")
    last = identity(samples[-1])
    result["points"] = last
    valid = [r["included"] and r["seconds"]==cadence for r in samples]
    if len(samples)<4 or not all(valid[-3:]):
        return dict(result,reason="末四次采样不连续或测点变化，暂停外推")
    timed = any("ready_at" in r for r in samples)
    if timed:
        result["protocol"] = "gateway-availability-v1"
        if any(not r.get("ready_at") or r["ready_at"] < r["timestamp"]
               for r in samples if not r["issues"]):
            return dict(result,reason="有效采样的首读时间缺失或早于采样，暂停多步评估")
    latest = features(samples[-4:])
    for horizon in STEPS:
        examples = []
        arrivals = {} if timed else None
        for i in range(3+horizon,len(samples)):
            if all(valid[i-horizon-2:i+1]) and identity(samples[i])==last:
                if timed:
                    arrivals[samples[i]["timestamp"]] = (
                        max(r["ready_at"] for r in samples[i-horizon-3:i-horizon+1]),
                        samples[i]["ready_at"])
                examples.append((samples[i]["timestamp"], features(samples[i-horizon-3:i-horizon+1]),
                                 samples[i]["kg_ch4_h"]))
        try:
            target = end + timedelta(seconds=cadence*horizon)
        except OverflowError:
            return dict(result,items=[],reason="预测日期超出范围")
        item = assess(examples,cadence,horizon,(target,latest,None),arrivals=arrivals)
        if timed and "projection" in item:
            ready = max(r["ready_at"] for r in samples[-4:])
            remaining = (target-ready).total_seconds()
            item["projection"].update(ready_at=ready, remaining_s=remaining)
            if remaining <= 0:
                item["projection"].update(value=None, lower=None, upper=None)
            elif item["final"]["test_ready"] > ready:
                item["projection"].update(lower=None, upper=None)
        result["items"].append(item)
    return result
