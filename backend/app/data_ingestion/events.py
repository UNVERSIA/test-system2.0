"""Retrospective event diagnostics. Never used for fitting or selection."""


def evaluate_events(test, forecasts, threshold, cadence, step, chosen, details, *, signal_threshold=None, issued_at=None):
    cutoff = threshold if signal_threshold is None else signal_threshold
    contiguous = [False] + [(b[0]-a[0]).total_seconds() == cadence
                            for a, b in zip(test, test[1:])]
    runs = []
    owners = {}
    for i, (t, _, y) in enumerate(test):
        if y <= threshold:
            continue
        if not contiguous[i] or i-1 not in owners:
            runs.append(dict(start=t, peak=y, left_unknown=not contiguous[i], samples=0))
        run = runs[-1]
        owners[i] = len(runs)-1
        run.update(end=t, peak=max(y, run["peak"]), samples=run["samples"]+1,
                   right_unknown=i+1 == len(test) or not contiguous[i+1])
    eligible = sum(not r["left_unknown"] for r in runs)
    result = dict(protocol="sample-rise-v1", eligible=eligible,
                  unknown=len(runs)-eligible, methods={})
    for method, values in forecasts.items():
        triggers = {}
        false = duplicates = uncertain = 0
        for i, value in enumerate(values):
            if value <= cutoff:
                continue
            if not contiguous[i]:
                uncertain += 1
                continue
            if values[i-1] > cutoff:
                continue
            idx = owners.get(i)
            if idx is None:
                false += 1
            elif runs[idx]["left_unknown"]:
                uncertain += 1
            elif idx in triggers:
                duplicates += 1
            else:
                issued = test[i][0]-step
                if issued_at is not None:
                    # A rising edge also needs the preceding forecast.
                    issued = max(issued_at[test[i][0]], issued_at[test[i-1][0]])
                lead = (runs[idx]["start"]-issued).total_seconds()
                status = "late" if lead <= 0 else (
                    "already_high" if test[i][1][0] > threshold else "early")
                triggers[idx] = dict(status=status, issued=issued, target=test[i][0],
                                     lead_seconds=lead)
        counts = {key:sum(t["status"] == key for t in triggers.values())
                  for key in ("early", "late", "already_high")}
        result["methods"][method] = dict(**counts, missed=eligible-len(triggers),
            false_starts=false, duplicates=duplicates, uncertain=uncertain,
            early_fraction=counts["early"]/eligible if eligible else None)
        if details and method == chosen:
            result["episodes"] = [dict(run, **triggers.get(i, dict(
                status="unknown" if run["left_unknown"] else "missed")))
                for i, run in enumerate(runs)]
    return result
