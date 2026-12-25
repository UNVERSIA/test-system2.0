from datetime import datetime, timedelta
import math

import pytest
from threadpoolctl import threadpool_limits
from backend.research.flux_candidates import evaluate, run


def test_later_observations_cannot_select_method_or_change_validation():
    series = [(datetime(2024,1,1)+timedelta(minutes=5*i), 2+math.sin(i*.3)) for i in range(180)]
    with threadpool_limits(limits=1):
        original = evaluate(series, 3)
        changed = evaluate(series[:-20]+[(t,y+20) for t,y in series[-20:]], 3)
    assert original["selected"] == changed["selected"]
    assert original["validation"] == changed["validation"]
    assert original["high"]["threshold"] == changed["high"]["threshold"]
    assert original["final"]["metrics"] != changed["final"]["metrics"]
    for fold in [*original["validation"],original["final"]]:
        assert fold["train_end"] <= fold["first_origin"]
        assert len(fold["metrics"]) == 11


def test_gap_drops_windows():
    series = [(datetime(2024,1,1)+timedelta(minutes=5*i), 1.) for i in range(150) if i != 70]
    assert evaluate(series, 6) == {"windows":131,"status":"insufficient"}


def test_pinned_input(tmp_path):
    path = tmp_path/"flux_data.csv"
    path.write_text("wrong")
    with pytest.raises(ValueError):
        run(path)
