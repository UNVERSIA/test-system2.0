"""Offline availability sensitivity on the synthetic week. Never issue a forecast."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from shadow_week import simulate


def score(rows, threshold, lead, known_high):
    scores = {}
    for method in ("persistence", "residual_forest", "forest_else_persistence"):
        hit = below = false_positive = true_negative = fallback = 0
        for estimates, seconds, actual in rows:
            if seconds < lead:
                continue
            key = method
            if method == "forest_else_persistence":
                key = "residual_forest" if "residual_forest" in estimates else "persistence"
                fallback += int(key == "persistence" and key in estimates)
            if key not in estimates:
                continue
            alert = estimates[key] >= threshold
            if actual >= threshold:
                hit += int(alert)
                below += int(not alert)
            else:
                false_positive += int(alert)
                true_negative += int(not alert)
        scores[method] = dict(hit=hit, below=below, no_timely_result_high=known_high-hit-below,
                              false_positive=false_positive, true_negative=true_negative,
                              fallback_used=fallback)
    return scores


def study(folder):
    from datetime import datetime
    data = simulate(folder)["review"]
    assert data["synthetic"] and data["total"]["off_grid"] == 0
    with closing(sqlite3.connect(folder/"week.db")) as db:
        rows = [(json.loads(f)["estimates"],
                 (datetime.fromisoformat(t)-datetime.fromisoformat(i)).total_seconds(),
                 json.loads(r)["kg_ch4_h"])
                for f,t,i,r in db.execute(
                    "SELECT forecast,target,issued,result FROM shadow_trials WHERE status='scored' AND target<=?",
                    (data["as_of"],))]
        no_issue = [r[0] for r in db.execute("SELECT kg_ch4_h FROM shadow_unissued")]
    assert len(rows) == data["total"]["scored"]
    assert len(no_issue) == data["total"]["unissued_observed"]
    runs = []
    for threshold in (1.1, 1.2, 1.3):
        known_high = sum(x >= threshold for x in no_issue + [r[2] for r in rows])
        for lead in (0, 3595):
            scores = score(rows, threshold, lead, known_high)
            if threshold == 1.2 and not lead:
                for key in ("persistence","residual_forest"):
                    for field in ("hit","below","false_positive"):
                        assert scores[key][field] == data["total"]["high"]["methods"][key][field]
            runs.append(dict(threshold_kg_ch4_h=threshold, min_lead_s=lead,
                             known_high=known_high, scores=scores))
    return dict(synthetic=True, source="shadow_week.py", due=data["total"]["due"],
                unknown=data["total"]["due"]-len(rows)-len(no_issue), runs=runs)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    (root/"work").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root/"work") as folder:
        result = study(Path(folder))
    (root/"docs/research/fallback_week.json").write_text(json.dumps(result, indent=2)+"\n","utf8")
