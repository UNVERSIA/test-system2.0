from datetime import timedelta

from app.data_ingestion.risk import risk_review
from test_horizons import series


def test_risk_is_invariant_to_future_targets_and_units():
    rows = [(t, [20, int(i % 12 == 0)], 50 if i % 12 == 0 else 20)
            for i, (t, _, _) in enumerate(series())]
    train, test = rows[:120], rows[120:]

    def score(sample, training=train):
        return risk_review(training, sample, 300, timedelta(minutes=5), True)

    result = score(test)
    assert result["threshold"] == 20 and result["positives"] == 10
    assert result["eligible"] == result["early"] == 3
    assert result["unknown"] == 1
    assert result["brier"] < result["baseline_brier"]
    assert result["false_points"] == result["false_starts"] == 0
    assert result["signals"] == 4
    assert all(0 <= p <= 1 for p in result["scores"])
    changed = score([(t, x, 20) for t, x, y in test])
    assert changed["scores"] == result["scores"]
    assert changed["false_starts"] == 3 and changed["early_fraction"] is None
    assert changed["false_points"] == 4
    scaled = score([(t, [x[0]/1000, x[1]], y/1000) for t, x, y in test],
                   [(t, [x[0]/1000, x[1]], y/1000) for t, x, y in train])
    assert scaled["early"] == 3 and scaled["threshold"] == .02


def test_sparse_ties_are_not_a_zero_risk_result():
    rows = [(t, x, 4 if i < 2 else 3) for i, (t, x, _) in enumerate(series())]
    result = risk_review(rows[:120], rows[120:], 300, timedelta(minutes=5))
    assert result["status"] == "insufficient" and result["positives"] == 2
    assert "scores" not in result and "brier" not in result
