from datetime import datetime, timedelta
from app.data_ingestion.events import evaluate_events


def review(actual, predicted, steps=1, minutes=None, initial=0):
    times = range(len(actual)) if minutes is None else minutes
    rows = [(datetime(2026,1,1)+timedelta(minutes=t),
             [actual[i-steps] if i >= steps else initial], actual[i])
            for i,t in enumerate(times)]
    return evaluate_events(rows, {"model": predicted}, 1, 60,
                           timedelta(minutes=steps), "model", True)


def test_merge_duplicate_and_late():
    events = review([1,2,3,2,0,2,2], [0,2,1,2,0,0,2])
    first, last = events["episodes"]
    assert first["peak"] == 3 and first["samples"] == 3
    assert first["lead_seconds"] == 60 and first["status"] == "early"
    assert last["right_unknown"] and last["status"] == "late"
    counts = events["methods"]["model"]
    assert counts["early_fraction"] == .5 and counts["duplicates"] == 1


def test_gap_and_boundary_are_not_onsets():
    events = review([2,2,2,1], [2,2,2,1], minutes=[1,2,6,7])
    assert events["eligible"] == 0 and events["unknown"] == 2
    assert events["episodes"][0]["right_unknown"]
    assert events["methods"]["model"]["early_fraction"] is None
    assert events["methods"]["model"]["uncertain"] == 2


def test_no_credit_for_continuous_false_signal_or_prior_high():
    events = review([0,0,2,0,2], [0,2,2,0,2], 2)
    counts = events["methods"]["model"]
    assert counts["missed"] == counts["false_starts"] == counts["already_high"] == 1
    assert counts["early"] == 0
    assert review([1,1], [1,2])["episodes"] == []


def test_actual_delivery_delay_changes_early_to_late():
    start = datetime(2026,1,1)
    test = [(start+timedelta(seconds=60*i),[0],v) for i,v in enumerate([0,2,0])]
    issued = {t:t-timedelta(seconds=60) for t,_,_ in test}
    issued[test[1][0]] = test[1][0]+timedelta(milliseconds=200)
    events = evaluate_events(test, {"a":[0,2,0]}, 1,60,timedelta(seconds=60),"a",True,
                             issued_at=issued)
    assert events["methods"]["a"]["late"] == 1
    assert events["episodes"][0]["lead_seconds"] == -.2
