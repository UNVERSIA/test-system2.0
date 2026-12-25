from datetime import datetime, timedelta

import pytest
from app.data_ingestion.rise import RiseAudit
from backend.research import flux_restart as study

NOW = datetime(2026,1,1)


def test_restart_does_not_count_window_boundary_or_fourth_transition():
    audit = RiseAudit(study.STEP, 2, 5, ("persistence",))
    for i,y in [(0,1),(1,2),(4,2),(5,1),(6,2),(7,1),(8,2),
                (11,1),(12,2),(13,1),(14,2)]:
        payload = {"estimates":{"persistence":1}} if i in (12,14) else None
        audit.add(NOW+study.STEP*i,y,payload,4 if i==12 else 5)
    r = audit.report()["restart"]
    assert (r["gaps"],r["high_on_return"],r["low_origins"],r["rises"])==(2,1,3,3)
    assert (r["timely"],r["late"],r["unissued"])==(1,1,1)
    assert [a["history"] for a in r["recent"][0]["first_rises"]]==[1,3]
    assert r["recent"][1]["gap_steps"]==2


def test_restart_recent_is_bounded():
    audit = RiseAudit(study.STEP,2,0,())
    for i in range(30):
        audit.add(NOW+study.STEP*(3*i),1)
        audit.add(NOW+study.STEP*(3*i+1),2)
    report = audit.report()["restart"]
    assert report["rises"]==29 and len(report["recent"])==20


def test_no_cross_gap_or_target_information(monkeypatch):
    calls = []
    predict = study.estimates
    def record(segment,memory):
        calls.append((list(segment),list(memory)))
        return predict(segment,memory)
    monkeypatch.setattr(study,"estimates",record)
    series = [(NOW+study.STEP*i,float(i)) for i in [*range(12),15,16,17,18,19]]
    result = study.replay(series)
    assert result["by_history"]==[1,1,1]
    assert calls[0][0]==[15] and calls[0][1][-1]==(10,11)
    assert calls[2][0]==[15,16,17] and (11,15) not in calls[2][1]
    assert calls[2][1][-1]==(16,17)
    assert study.replay(series[:13]+[(t,v+100) for t,v in series[13:]])["line"]==result["line"]
    assert calls[3]==calls[0]
    with pytest.raises(ValueError):
        study.replay(series+series[-1:])


def test_invalid_source(tmp_path):
    path = tmp_path/"flux_data.csv"
    path.write_text("unverified")
    with pytest.raises(ValueError):
        study.run(path)


def test_input_window_resets_on_invalid_or_skipped_period():
    from app.data_ingestion.shadow import window_status
    def row(i,bad=False):
        return dict(stamp=(NOW+i*study.STEP).isoformat(),issues=["bad"] if bad else [])
    frames = [row(i) for i in range(4)]
    assert window_status(frames,study.STEP)["reason"]=="complete"
    assert window_status(frames+[row(6)],study.STEP)==dict(samples=1,required=4,reason="gap")
    assert window_status(frames+[row(4,True),row(5),row(6)],study.STEP)==dict(
        samples=2,required=4,reason="invalid_input")
    assert window_status([],study.STEP)==dict(samples=0,required=4,reason="warmup")
