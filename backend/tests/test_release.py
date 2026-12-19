import json

import pytest
from app.release import snapshot, verify, CONFIG, MODULES


def test_station_version_tracks_sources_and_assets(tmp_path):
    web = tmp_path / ("a" * 32)
    (web / "assets").mkdir(parents=True)
    source = tmp_path / "backend/app/main.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"v1")
    config = tmp_path / CONFIG
    config.parent.mkdir(parents=True)
    config.write_bytes(b"{}")
    (tmp_path / "GitHub").mkdir()
    for module in MODULES:
        (tmp_path / "GitHub" / (module+".py")).write_bytes(b"v1")
    (web / "index.html").write_bytes(b"entry")
    script = web / "assets/station.js"
    script.write_bytes(b"js")
    manifest = tmp_path / "release.json"
    manifest.write_text(json.dumps({"directory": web.name, "files": snapshot(web, tmp_path)}))
    release, files = verify(manifest, tmp_path)
    assert len(release) == 12
    assert set(files) == {"/index.html", "/assets/station.js"}
    for target in [script, source, config]:
        original = target.read_bytes()
        target.write_bytes(b"changed")
        with pytest.raises(RuntimeError, match="版本不匹配"):
            verify(manifest, tmp_path)
        target.write_bytes(original)
    (web / "index.html").unlink()
    with pytest.raises(RuntimeError, match="缺失"):
        verify(manifest, tmp_path)


def test_station_rejects_unexpected_root_file(tmp_path):
    (tmp_path / "accounts.json").write_text("{}")
    with pytest.raises(RuntimeError, match="预期之外"):
        snapshot(tmp_path, tmp_path)


def test_station_factor_identity_and_thread_isolation(tmp_path, monkeypatch):
    from app.main import calculator, factor_db
    from factor_database import CarbonFactorDatabase
    from carbon_calculator import CarbonCalculator

    assert calculator.factor_db is factor_db
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WATER_DATA_DIR", str(tmp_path / "station"))
    station = CarbonFactorDatabase()
    other = CarbonFactorDatabase(str(tmp_path / "other/factors.db"))
    try:
        assert station._get_connection() is not other._get_connection()
        station.update_factor("电力", .12345, "kg/kWh", "中国", "2020-01-01")
        assert station.get_factor("电力", "中国", "2020-01-02") == .12345
        assert other.get_factor("电力", "中国", "2020-01-02") != .12345
        default = CarbonCalculator()
        assert default.factor_db.db_path == station.db_path
        assert not (tmp_path / "data").exists()
        default.factor_db._close_connection()
    finally:
        station._close_connection()
        other._close_connection()


def test_offline_inventory_rejects_extra_or_damaged_files(tmp_path):
    from research.station_runtime import digest, verify as verify_bundle

    wheel = tmp_path/"wheels"/"dependency.whl"
    wheel.parent.mkdir()
    wheel.write_bytes(b"original")
    (tmp_path/"bundle.json").write_text(json.dumps({
        "release":"demo", "files":{"wheels/dependency.whl":digest(wheel)}
    }))
    assert verify_bundle(tmp_path) == "demo"
    wheel.write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="Bundle mismatch"):
        verify_bundle(tmp_path)
    wheel.write_bytes(b"original")
    (tmp_path/"accounts.json").write_bytes(b"{}")
    with pytest.raises(RuntimeError, match="Bundle mismatch"):
        verify_bundle(tmp_path)
