"""Streaming high-run review for issued and observed unissued targets."""
from collections import deque


class RiseAudit:
    def __init__(self, step, threshold, min_lead, methods):
        self.step = step
        self.threshold = threshold
        self.min_lead = min_lead
        self.previous = None
        self.current = None
        self.recent = deque(maxlen=30)
        self.runs = self.unknown = self.closed = 0
        self.methods = {name:dict(hit=0, below=0, late=0, unavailable=0, unissued=0,
                                  min_hit_lead_s=None) for name in methods}

    def add(self, target, actual, payload=None, lead=None):
        if self.threshold is None:
            return
        adjacent = self.previous is not None and target-self.previous == self.step
        self.previous = target
        if not adjacent:
            self.current = None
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
                estimates = dict(payload["estimates"]) if payload else {}
                side = payload.get("comparison") if payload else None
                if side and side.get("version") == "trend-v1":
                    estimates.update(ses=side["ses"], hybrid=estimates[side["source"]])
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
        return dict(protocol="observed-rise-v1", runs=self.runs, eligible=self.runs-self.unknown,
                    left_unknown=self.unknown, right_unknown=self.runs-self.closed,
                    methods=self.methods, recent=list(reversed(self.recent)))
