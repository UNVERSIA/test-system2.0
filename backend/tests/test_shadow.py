from datetime import timedelta
from app.data_ingestion import shadow
from test_gateway_outlet import setup, sample, NOW


def enabled(reg):
    reg["outlets"][0]["shadow_cadence_s"] = 60


def issue(gw, s):
    shadow.issue(gw, lambda: NOW+timedelta(seconds=s))


def trial(folder):
    gw = setup(folder, enabled)
    for i in range(4):
        sample(gw,i*60+1,(i*60,)*4)
    issue(gw,182)
    return gw


def test_prospective_persisted_and_exact_target(tmp_path):
    gw = trial(tmp_path)
    issue(gw,183)
    before = sample(gw,184,(180,)*4)["outlet"]["shadow"]["trials"]
    assert len(before)==1 and before[0]["lead_s"]==58
    assert before[0]["status"]=="pending" and not before[0]["result"]
    gw = setup(tmp_path,enabled)
    result = sample(gw,241,(240,)*4,pressure=105000)["outlet"]["shadow"]
    assert result["scored"]==1 and result["paired"]==0
    row = result["trials"][0]
    assert row["estimates"]==before[0]["estimates"]
    assert row["result"]["kg_ch4_h"]>row["estimates"]["persistence"]
    assert sample(gw,500,(480,)*4)["outlet"]["shadow"]==result


def test_late_issue_and_skipped_targets(tmp_path):
    gw = trial(tmp_path)
    assert sample(gw,301,(300,)*4)["outlet"]["shadow"]["trials"][0]["status"]=="pending"
    result = sample(gw,361,(360,)*4)["outlet"]["shadow"]
    assert result["scored"]==0 and result["trials"][0]["status"]=="missing"
    issue(gw,362)
    assert len(sample(gw,363,(360,)*4)["outlet"]["shadow"]["trials"])==1


def test_invalid_and_revision_isolation(tmp_path):
    gw = trial(tmp_path)
    trial_row = sample(gw,241,(240,)*4,quality="BAD")["outlet"]["shadow"]["trials"][0]
    assert trial_row["status"]=="invalid" and trial_row["result"]["kg_ch4_h"] is None
    gw = setup(tmp_path,lambda reg:reg["outlets"][0].update(shadow_cadence_s=120))
    assert not sample(gw,242,(240,)*4)["outlet"]["shadow"]["trials"]


def test_forest_paired_only_and_no_backfill(tmp_path):
    gw = setup(tmp_path,enabled)
    for i in range(35):
        sample(gw,i*60+1,(i*60,)*4)
    issue(gw,2100)
    issue(gw,2057)
    assert not sample(gw,2043,(2040,)*4)["outlet"]["shadow"]["trials"]
    issue(gw,2044)
    report = sample(gw,2101,(2100,)*4)["outlet"]["shadow"]
    assert report["paired"]==1 and len(report["paired_mae"])==4
    assert report["trials"][0]["train_count"]==31
    assert max(report["paired_mae"].values())<1e-9
