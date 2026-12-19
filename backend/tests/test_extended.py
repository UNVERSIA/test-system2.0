import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))
from app.main import app, virtual_plant

client = TestClient(app)
RECORD = {
    "日期": "2025-01-01", "处理水量(m³)": 10000, "电耗(kWh)": 3000,
    "PAC投加量(kg)": 200, "PAM投加量(kg)": 50, "次氯酸钠投加量(kg)": 100,
    "臭氧投加量(kg)": 80, "进水COD(mg/L)": 200, "出水COD(mg/L)": 50,
    "进水TN(mg/L)": 40, "出水TN(mg/L)": 15,
}


def test_formula_whitelist_and_history():
    response = client.post("/api/formulas/evaluate", json={
        "name": "测试公式", "expression": "sqrt(energy) + water_flow / 100",
        "variables": {"energy": 2500, "water_flow": 10000},
    })
    assert response.status_code == 200
    assert response.json()["result"]["result"] == pytest.approx(150)
    assert client.get("/api/formulas/history").json()["history"]
    for expression in ["__import__('os').system('echo unsafe')", "water_flow / 0", "unknown + 1"]:
        denied = client.post("/api/formulas/evaluate", json={
            "name": "非法公式", "expression": expression, "variables": {"water_flow": 10000},
        })
        assert denied.status_code == 422


def test_process_parameter_update_and_uploaded_readonly():
    client.post("/api/virtual-plant/reset")
    response = client.patch("/api/virtual-plant/units/coarse_screen", json={
        "flow_m3_d": 12345, "level_pct": 67, "methane_mg_l": 0.42,
        "temperature": 23, "pH": 7.2, "energy_kwh": 1666,
        "description": "迁移验证说明", "notes": "迁移验证笔记",
    })
    assert response.status_code == 200
    unit = next(item for item in response.json()["state"]["units"] if item["unit_id"] == "coarse_screen")
    assert unit["outflow_m3_d"] == 12345
    assert unit["water_quality"]["temperature"] == 23
    assert unit["process_values"]["description"] == "迁移验证说明"
    original = virtual_plant.replay_engine
    try:
        virtual_plant.replay_engine = object()
        denied = client.patch("/api/virtual-plant/units/coarse_screen", json={"flow_m3_d": 1})
        assert denied.status_code == 422
        assert "只读" in denied.json()["detail"]
    finally:
        virtual_plant.replay_engine = original
        client.post("/api/virtual-plant/reset")


def test_game_submit_unlock_previous_and_reset():
    client.post("/api/game/reset")
    try:
        assert client.post("/api/game/next").status_code == 409
        state = client.get("/api/game/state").json()
        order = [item["name"] for item in state["level"]["correct"]]
        passed = client.post("/api/game/submit", json={"level": 0, "order": order})
        assert passed.status_code == 200
        assert passed.json()["correct"] is True
        assert passed.json()["state"]["score"] == 100
        following = client.post("/api/game/next")
        assert following.status_code == 200
        assert following.json()["current_level"] == 1
        assert following.json()["levels"][1]["unlocked"] is True
        assert client.post("/api/game/previous").json()["current_level"] == 0
    finally:
        client.post("/api/game/reset")


def test_optimization_analysis_and_prediction_ranges():
    response = client.post("/api/optimization/analyze", json={
        "records": [RECORD], "scenario": {"aeration_adjust": -10, "pac_adjust": -5},
    })
    assert response.status_code == 200
    payload = response.json()
    assert payload["strategy_comparison"]
    assert payload["sensitivity"]
    assert payload["parameter_optimization"]["success"] is True
    prediction = client.post("/api/prediction/predict", json={"records": [RECORD], "months": 1})
    assert prediction.status_code == 200
    result = prediction.json()
    assert result["mode"] == "fallback"
    assert len(result["records"]) == 30
    assert result["history_range"]["start"].startswith("2025-01-01")
    assert result["prediction_range"]["start"]
    assert "日期" in result["records"][0]

def test_baseline_reproducible_after_last_observation(monkeypatch):
    from app import forecast
    monkeypatch.delenv("WATER_LSTM_ENABLED", raising=False)
    payload = {"records": [dict(RECORD, 日期="2025-02-28"), RECORD], "months": 1}
    first = client.post("/api/prediction/predict", json=payload).json()
    assert first == client.post("/api/prediction/predict", json=payload).json()
    assert first["prediction_range"]["start"].startswith("2025-03-01")
    assert first["records"][0]["predicted_CO2eq"] == first["history_records"][-1]["total_CO2eq"]
    assert "lower_bound" not in first["records"][0]
    monkeypatch.setenv("WATER_LSTM_ENABLED", "1")
    def fail(*args, **kwargs):
        raise OSError("unavailable")
    monkeypatch.setattr(forecast.subprocess, "run", fail)
    assert client.post("/api/prediction/predict", json=payload).json()["records"] == first["records"]
    assert client.post("/api/prediction/load").json()["loaded"] is False
