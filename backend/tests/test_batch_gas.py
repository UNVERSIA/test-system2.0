from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.data_ingestion.batch_gas import BatchQuery, calculate
from app.data_ingestion.schemas import NormalizedRecord
from app.data_ingestion.gas import FIELDS


T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
BASE = "/api/virtual-plant/ingestion"


def query(**changes):
    opts = dict(import_id="synthetic", revision="v1", unit_id="odor_system", location="A",
                max_gap_seconds=600, cadence_seconds=300, confirmed_dry_absolute=True)
    return BatchQuery(**{**opts, **changes})


def frame(minute, concentration=0.1, location="A"):
    rows = []
    values = {"ch4_concentration": concentration, "gas_flow": 1000,
              "gas_pressure": 101.325, "gas_temperature": 0}
    for tag, (_, unit) in FIELDS.items():
        rows.append(NormalizedRecord(timestamp=T0+timedelta(minutes=minute), unit_id="odor_system",
                    sensor_location=location, source_tag=tag, standard_tag=tag, value=values[tag],
                    source_unit=unit, unit=unit, source_row=len(rows)+1, quality_code="GOOD"))
    return rows


def test_partial_mass_does_not_extrapolate_or_bridge():
    rows = frame(0) + frame(5, 0.2) + frame(25) + frame(30)[:-1] + frame(35) + frame(37, 0)
    rows += frame(5, 40, location="B")
    result = calculate(rows, query(start=T0-timedelta(minutes=2), end=T0+timedelta(minutes=38)))
    assert result["coverage"] == pytest.approx(7/40)
    assert result["excluded_seconds"] == {"首尾未观测":180, "超过最大间隔":1200, "端点数据不合格":600}
    assert sum(result["excluded_seconds"].values()) + result["covered_seconds"] == result["duration_seconds"]
    assert result["covered_kg_ch4"] == pytest.approx(0.71574*(1.5*5+0.5*2)/60, rel=0.0002)
    assert result["samples"][3]["kg_ch4_h"] is None
    screened = calculate(rows, query(confirmed_dry_absolute=False))
    assert screened["covered_kg_ch4"] is None
    assert all(r["kg_ch4_h"] is None for r in screened["samples"])


def test_zero_is_distinct_from_unavailable():
    result = calculate(frame(0), query(backtest=True))
    assert result["coverage"] is None and result["covered_kg_ch4"] is None
    assert result["evaluation"]["status"] == "insufficient"
    assert calculate(frame(0,0)+frame(5,0), query())["covered_kg_ch4"] == 0
    for changed in ("quality_code", "equipment_id", "source_tag"):
        rows = frame(0) + frame(5)
        setattr(rows[-1], changed, "changed")
        assert calculate(rows, query())["covered_kg_ch4"] is None
    with pytest.raises(ValueError):
        calculate(frame(0), query(backtest=True, confirmed_dry_absolute=False))


def test_causal_holdout_and_window_breaks():
    rows = sum((frame(i*5, (i%13+1)*0.01) for i in range(85)), [])
    rows[4*10].quality_code = "BAD"
    first = calculate(rows, query(backtest=True))["evaluation"]
    assert first["windows"] == 85-4-5
    assert first["train_end"] < first["test_start"]
    assert first["train_count"] + first["test_count"] == first["windows"]
    assert first["metrics"]["residual_forest"]["mae"] >= 0
    rows[-4].value = 50
    after = calculate(rows, query(backtest=True))["evaluation"]
    assert first["predictions"][:-1] == after["predictions"][:-1]
    assert first["predictions"][-1]["actual"] != after["predictions"][-1]["actual"]
    for name in ("persistence", "rolling_mean", "residual_forest", "relative_forest"):
        assert first["predictions"][-1][name] == after["predictions"][-1][name]


def test_standardized_outlet_api():
    data = Path(__file__).parents[2] / "data/demo/deidentified_outlet_series.csv"
    with TestClient(app) as client:
        uploaded = client.post(BASE + "/upload", files={"file": (data.name,data.read_bytes(),"text/csv")}).json()
        uid = uploaded["import_id"]
        try:
            req = {"import_id": uid}
            mapping = client.post(BASE+"/detect", json=req).json()
            assert client.post(BASE+"/mapping", json={**req, "timestamp_column":mapping["timestamp_column"],
                                                       "mappings":mapping["mappings"]}).is_success
            assert client.post(BASE+"/standardize", json={**req, "site":"合成演示"}).is_success
            revision = client.get(BASE+"/imports/"+uid).json()["revision"]
            options = client.get(BASE+f"/archive/{uid}/gas-outlets", params={"revision":revision}).json()
            assert options["outlets"] == [{"unit_id":"odor_system","location":"A","count":188}]
            payload = query(import_id=uid,revision=revision,backtest=True,max_gap_seconds=300).model_dump(mode="json")
            res = client.post(BASE+"/archive/gas-report", json=payload)
            assert res.is_success, res.text
            report = res.json()
            assert report["source_classification"] == "DEIDENTIFIED_DEMO"
            assert report["valid_points"] == 186
            assert report["covered_seconds"] == 181*300
            assert report["evaluation"]["status"] == "evaluated"
            print(report["covered_kg_ch4"], report["evaluation"]["metrics"], report["evaluation"]["windows"])
            assert client.post(BASE+"/archive/gas-report", json={**payload,"revision":"expired"}).status_code == 422
        finally:
            client.delete(BASE+"/imports/"+uid)


def test_change_explanation_reconciles_and_skips_gaps():
    rows = frame(0,0)+frame(5,.2)+frame(25,30)
    for r in rows[4:8]:
        if r.standard_tag == "gas_flow":
            r.value *= 2
        if r.standard_tag == "gas_temperature":
            r.value += 10
    change = calculate(rows, query())["change"]
    assert change["end"] == T0+timedelta(minutes=5)
    by_tag = {d["metric"]:d["contribution"] for d in change["drivers"]}
    assert by_tag["gas_flow"] > 0 and by_tag["gas_temperature"] < 0
    assert by_tag["gas_pressure"] == 0
    assert sum(by_tag.values()) == pytest.approx(change["delta"])
    assert calculate(rows,query(confirmed_dry_absolute=False))["change"] is None
    assert calculate(frame(0)+frame(25),query())["change"] is None
    assert calculate(frame(0)+frame(5),query())["change"]["delta"] == 0


def test_peak_counts_use_only_training_values():
    from app.data_ingestion.backtest import high_values
    train = [(None,None,i) for i in range(1,11)]
    score = high_values(train,[9,10,11,2],{"model":[11,10,8,1]})
    assert score["threshold"] == 9 and score["actual_count"] == 2
    assert score["counts"]["model"] == dict(hits=1,missed=1,false_positives=1,recall=.5)
    flat = high_values(train,[9,8],{"model":[10,8]})
    assert flat["counts"]["model"]["recall"] is None


def test_expanding_windows_are_causal_disjoint_and_calibrated():
    from app.data_ingestion.backtest import rolling_validation
    rows = [(i, [i%6, 1, 2, 3, 4], float(i%9)) for i in range(143)]
    assert rolling_validation(rows[:139])["status"] == "insufficient"
    with pytest.raises(ValueError):
        rolling_validation(rows[::-1])
    result = rolling_validation(rows)
    assert result["test_count"] == 143-143*55//100
    folds = result["folds"]
    combined = []
    for f in folds:
        assert f["train_end"] < f["selection_end"] < f["calibration_end"] < f["test_start"] <= f["test_end"]
        assert f["rank"] <= f["calibration_count"]
        assert f["selection_mae"][f["selected"]] == min(f["selection_mae"].values())
        assert f["covered"] == sum(p["lower"] <= p["actual"] <= p["upper"] for p in f["predictions"])
        assert f["upper_check"]["missed"] <= f["high_values"]["counts"]["selected"]["missed"]
        assert all(p["lower"]>=0 and p["selected"]==p[f["selected"]] for p in f["predictions"])
        combined.extend(f["predictions"])
    assert [p["timestamp"] for p in combined] == list(range(143*55//100,143))
    assert result["covered"] == sum(f["covered"] for f in folds)
    assert result["metrics"]["selected"]["mae"] == pytest.approx(
        sum(abs(p["actual"]-p["selected"]) for p in combined)/len(combined))
    # Replace all later targets. Neither the earlier forecasts nor the next
    # model choice and calibration are allowed to use those outcomes.
    t = folds[1]["test_start"]
    changed = [(i,x,999. if i>=t else y) for i,x,y in rows]
    later = rolling_validation(changed)["folds"]
    assert later[0] == folds[0]
    for field in ("selected","selection_mae","radius"):
        assert later[1][field] == folds[1][field]
    assert later[1]["high_values"]["threshold"] == folds[1]["high_values"]["threshold"]
    assert later[1]["metrics"] != folds[1]["metrics"]


def test_rolling_zero_series_ties_and_absent_peaks():
    from app.data_ingestion.backtest import rolling_validation
    result = rolling_validation([(i,[0.]*5,0.) for i in range(140)])
    assert result["coverage"] == 1 and result["mean_width"] == 0
    assert result["recall"] is None and result["upper_check"]["recall"] is None
    assert all(f["selected"]=="persistence" for f in result["folds"])


def test_gateway_backtest_purges_delayed_inputs_and_each_boundary():
    from app.data_ingestion.backtest import evaluate
    rows = [r for i in range(164) for r in frame(i*5, .1+(i%11)*.001)]
    samples = calculate(rows, query())["samples"]
    for sample in samples:
        sample["ready_at"] = sample["timestamp"] + timedelta(seconds=2)
    # Last train label in the first rolling fold is not available until after
    # every selection feature window containing its value has expired.
    samples[51]["ready_at"] = samples[56]["timestamp"]
    # At equality there is no time to forecast the next sample.
    samples[151]["ready_at"] = samples[152]["timestamp"]
    report = evaluate(samples, 300)
    assert report["windows"] == 160
    timing = report["timing"]
    assert timing["expired"] == 5 and timing["unavailable_labels"] == 1
    assert report["train_count"] == 107 and report["test_count"] == 47
    assert report["test_start"] == samples[116]["timestamp"]
    assert samples[152]["timestamp"] not in {p["timestamp"] for p in report["predictions"]}
    assert timing["blocks"][1]["min_lead_s"] == 298
    for fold in report["rolling"]["folds"]:
        blocks = fold["timing"]["blocks"]
        for block in blocks[:-1]:
            assert block["last_observed"] <= block["cutoff"]
        assert all(b["retained"] + b["expired"] + b["unavailable_labels"] == b["candidates"] for b in blocks)
        assert len(fold["predictions"]) == fold["test_count"] == blocks[-1]["retained"]
    samples[51]["kg_ch4_h"] += 100
    revised = evaluate(samples, 300)
    assert revised["rolling"]["folds"][0] == report["rolling"]["folds"][0]


def test_gateway_backtest_rejects_missing_clock_and_exhausted_test():
    from app.data_ingestion.backtest import evaluate
    samples = calculate([r for i in range(104) for r in frame(i*5)], query())["samples"]
    samples[1]["ready_at"] = samples[1]["timestamp"]
    assert "首读时间" in evaluate(samples, 300)["reason"]
    for sample in samples:
        sample["ready_at"] = sample["timestamp"] + timedelta(seconds=300)
    result = evaluate(samples, 300)
    assert result["status"] == "insufficient" and result["timing"]["expired"] == 100
    assert "predictions" not in result
    samples[2]["ready_at"] = T0
    assert "早于采样" in evaluate(samples, 300)["reason"]
