"""Retrospective high-target classification. Never feeds the control or alarm path."""
from .backtest import SEED, training_p90
from .events import evaluate_events

CUTOFF = .20


def risk_review(train, test, cadence, step, details=False, *, issued_at=None):
    from sklearn.ensemble import RandomForestClassifier

    threshold = training_p90(train)
    labels = [int(y > threshold) for _, _, y in train]
    positives = sum(labels)
    result = dict(protocol="high-target-v1", threshold=threshold, cutoff=CUTOFF,
                  positives=positives, train_count=len(train), count=len(test))
    if positives < 3:
        return dict(result, status="insufficient")

    model = RandomForestClassifier(n_estimators=64, max_depth=5, min_samples_leaf=5,
                                   random_state=SEED, n_jobs=1)
    model.fit([x for _, x, _ in train], labels)
    scores = model.predict_proba([x for _, x, _ in test])[:, 1].tolist()
    actual = [y > threshold for _, _, y in test]
    prevalence = positives / len(train)
    loss = sum((p-y)**2 for p, y in zip(scores, actual)) / len(test)
    baseline = sum((prevalence-y)**2 for y in actual) / len(test)
    events = evaluate_events(test, {"risk": scores}, threshold, cadence, step,
                             "risk", details, signal_threshold=CUTOFF, issued_at=issued_at)
    result.update(status="evaluated", prevalence=prevalence, brier=loss,
                  baseline_brier=baseline, actual=sum(actual),
                  false_points=sum(p > CUTOFF and not y for p, y in zip(scores, actual)),
                  signals=sum(p > CUTOFF for p in scores),
                  eligible=events["eligible"], unknown=events["unknown"],
                  **events["methods"]["risk"])
    if details:
        result.update(scores=scores, episodes=events["episodes"])
    return result
