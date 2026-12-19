import pytest
from fastapi.testclient import TestClient
from app.main import app

url = "/api/carbon/methane-inventory"
sample = dict(year=2025, evidence="示例", pathway="domestic-central-aerobic",
              tow_kg_bod=10000, sludge_kg_bod=2000, recovered_kg_ch4=4, non_fossil=False)


def test_inventory_defaults():
    with TestClient(app) as client:
        data = client.post(url, json=sample).json()
        assert data["net_kg_ch4"] == pytest.approx(140)
        assert data["kg_co2e"] is None
        assert data["method"]["mcf"] == .03
        assert data["method"]["ef_kg_ch4_per_kg_bod"] == .018
        assert data["method"] == client.get("/api/carbon/methane-method").json()
        result = client.post(url, json=dict(sample, non_fossil=True)).json()
        assert result["kg_co2e"] == pytest.approx(3780)
        for change in [dict(mcf=.003), dict(pathway="anaerobic"), dict(sludge_kg_bod=11000),
                       dict(tow_kg_bod=None), dict(sludge_kg_bod=-1), dict(non_fossil="true"),
                       dict(recovered_kg_ch4=150), dict(evidence=" "), dict(recovered_kg_ch4=False)]:
            assert client.post(url, json=dict(sample, **change)).status_code == 422


def test_legacy_reversed_or_missing_cod_rejected():
    row = {"处理水量(m³)":100, "进水TN(mg/L)":50, "出水TN(mg/L)":10, "进水COD(mg/L)":100}
    with TestClient(app) as client:
        for value in [None, -10, 120, True]:
            row["出水COD(mg/L)"] = value
            assert client.post("/api/carbon/direct", json={"records":[row]}).status_code == 422


def test_synthetic_years_and_no_fabricated_fallback(tmp_path, monkeypatch):
    from data_simulator import DataSimulator, CarbonCalculator
    sim = DataSimulator()
    cod_in, cod_out, tn_in, tn_out = sim.generate_water_quality(2922)
    assert (cod_in >= cod_out).all() and (cod_out >= 0).all()
    assert (tn_in >= tn_out).all() and (tn_out >= 0).all()
    assert cod_in[-365:].mean() > 150 and tn_in[-365:].mean() > 20
    def fail(*args):
        raise ValueError("缺少依据")
    monkeypatch.setattr(CarbonCalculator, "calculate_direct_emissions", fail)
    monkeypatch.setenv("WATER_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="缺少依据"):
        sim.generate_simulated_data(str(tmp_path / "synthetic.csv"))
    assert not (tmp_path / "synthetic.csv").exists()


def test_sludge_conversion_and_material_balance():
    raw = dict(sample, raw_dry_t=2.5, sludge_source=" 原污泥台账 ", raw_basis_confirmed=True)
    del raw["sludge_kg_bod"]
    with TestClient(app) as client:
        for key, expected in [("mixed", 2000), ("digested", 2500), ("no_primary", 2900)]:
            raw["sludge_profile"] = key
            result = client.post(url, json=raw).json()
            assert result["sludge_kg_bod"] == pytest.approx(expected)
            assert result["net_kg_ch4"] == pytest.approx((10000-expected)*.018-4)
            assert result["inputs"]["sludge_source"] == "原污泥台账"
            assert result["conversion"]["dry_kg"] == 2500
        for change in [dict(sludge_profile="primary"),dict(sludge_kg_bod=123),dict(raw_basis_confirmed=False),
                       dict(sludge_source=" "),dict(raw_dry_t=-1),dict(raw_dry_t=10),dict(k=1)]:
            assert client.post(url, json=dict(raw, **change)).status_code == 422
        result = client.post(url, json=dict(raw, raw_dry_t=8)).json()
        lo, hi = result["conversion"]["sensitivity"]
        assert lo["net_kg_ch4"] == pytest.approx(32)
        assert hi["net_kg_ch4"] is None and hi["reason"] == "S 超过输入负荷"
        result = client.post(url, json=dict(raw, recovered_kg_ch4=120)).json()
        assert result["conversion"]["sensitivity"][1]["reason"] == "回收量超过估算产生量"
