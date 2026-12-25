"""Streaming high-run review for issued and observed unissued targets."""
from collections import deque


class RiseAudit:
    def __init__(self, step, threshold, min_lead, methods):
        self.step = step
        self.threshold = threshold
        self.min_lead = min_lead
        self.previous = None
        self.recovery_count = None
        self.restart = dict(gaps=0, high_on_return=0, low_origins=0, rises=0,
                            unissued=0, late=0, timely=0)
        self.recoveries = deque(maxlen=20)
        self.current = None
        self.disagreements = deque(maxlen=30)
        self.paired = dict(disagreements=0, n=0, rises=0, warmup=0, methods={
            k:dict(hit=0, false_positive=0) for k in ("hybrid","adaptive")})
        self.recent = deque(maxlen=30)
        self.runs = self.unknown = self.closed = 0
        self.methods = {name:dict(hit=0, below=0, late=0, unavailable=0, unissued=0,
                                  min_hit_lead_s=None) for name in methods}

    def add(self, target, actual, payload=None, lead=None):
        if self.threshold is None:
            return
        adjacent = self.previous is not None and target-self.previous == self.step
        # Never infer a break at the query boundary. The first value after
        # an internal gap cannot establish the direction of the transition.
        if self.previous is not None and not adjacent:
            gap_steps = (target-self.previous)//self.step-1
            self.recovery_count = 0
            self.restart["gaps"] += 1
            self.restart["high_on_return"] += int(actual >= self.threshold)
            self.recoveries.append(dict(returned=target.isoformat(), gap_steps=gap_steps,
                high_on_return=actual>=self.threshold, first_rises=[]))
        if self.recovery_count is not None:
            n = self.recovery_count
            if 1 <= n <= 3 and self.current is None:
                self.restart["low_origins"] += 1
                if actual >= self.threshold:
                    state = "unissued" if payload is None else "late" if lead < self.min_lead else "timely"
                    self.restart["rises"] += 1
                    self.restart[state] += 1
                    self.recoveries[-1]["first_rises"].append(dict(target=target.isoformat(),
                        history=n, status=state, actual=actual, lead_s=lead))
            self.recovery_count = n+1 if n<3 else None
        self.previous = target
        if not adjacent:
            self.current = None
        # Compare only transitions from an observed low. Exclude gaps,
        # recoveries, continued highs, late forecasts and pre-upgrade rows.
        estimates = {}
        if adjacent and self.current is None and payload:
            estimates = dict(payload["estimates"])
            side = payload.get("comparison")
            if side and side.get("version") == "trend-v1":
                estimates.update(ses=side["ses"], hybrid=estimates[side["source"]])
            slope = payload.get("slope")
            if slope and slope.get("version") == "adaptive-slope-v1":
                estimates["adaptive"] = slope["estimate"]
                if "hybrid" in estimates and lead >= self.min_lead:
                    high = actual >= self.threshold
                    self.paired["n"] += 1
                    self.paired["rises"] += int(high)
                    self.paired["warmup"] += int(slope["informative"] < 8)
                    if (estimates["adaptive"] >= self.threshold) != (estimates["hybrid"] >= self.threshold):
                        self.paired["disagreements"] += 1
                        self.disagreements.append(dict(target=target.isoformat(), lead_s=lead,
                            hybrid=estimates["hybrid"], adaptive=estimates["adaptive"],
                            actual=actual, high=high, weight=slope["weight"], informative=slope["informative"]))
                    for name, counts in self.paired["methods"].items():
                        if estimates[name] >= self.threshold:
                            counts["hit" if high else "false_positive"] += 1
        if actual < self.threshold:
            if self.current is not None:
                self.current["right_unknown"] = False
                self.closed += 1
            self.current = None
            return
        if self.current is None:
            self.runs += 1
            self.unknown += int(not adjacent)
            outcomes = {}
            if adjacent:
                for name, counts in self.methods.items():
                    if payload is None:
                        state = "unissued"
                    elif name not in estimates:
                        state = "unavailable"
                    elif lead < self.min_lead:
                        state = "late"
                    elif estimates[name] < self.threshold:
                        state = "below"
                    else:
                        state = "hit"
                        old = counts["min_hit_lead_s"]
                        counts["min_hit_lead_s"] = lead if old is None else min(old,lead)
                    counts[state] += 1
                    outcomes[name] = state
            self.current = dict(start=target.isoformat(), left_unknown=not adjacent,
                                right_unknown=True, samples=0, peak=actual,
                                first_lead_s=lead, outcomes=outcomes)
            self.recent.append(self.current)
        row = self.current
        row.update(end=target.isoformat(), samples=row["samples"]+1, peak=max(row["peak"], actual))

    def report(self):
        if self.threshold is None:
            return None
        return dict(restart=dict(**self.restart,recent=list(reversed(self.recoveries))),
                    protocol="observed-rise-v1", runs=self.runs, eligible=self.runs-self.unknown,
                    left_unknown=self.unknown, right_unknown=self.runs-self.closed,
                    paired=dict(**self.paired, recent=list(reversed(self.disagreements))), methods=self.methods, recent=list(reversed(self.recent)))
