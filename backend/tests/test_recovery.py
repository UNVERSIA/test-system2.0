import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from app import recovery as r, storage


@pytest.fixture
def station(tmp_path):
    live = tmp_path/"site"
    r.initialize(live, "北厂")
    with closing(sqlite3.connect(live/r.FACTORS)) as db, db:
        db.execute("CREATE TABLE factors(value REAL)")
        db.execute("CREATE TABLE factor_history(value REAL)")
        db.execute("INSERT INTO factors VALUES(1.23)")
    return live


def test_wal_snapshot_verified_restore_and_no_replace(station, tmp_path):
    backup, target = tmp_path/"backup", tmp_path/"target"
    with closing(sqlite3.connect(station/r.FACTORS)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        db.execute("INSERT INTO factors VALUES(2.34)")
        db.commit()
        meta = r.create(station, backup, "北厂")
    assert meta["tables"]["factors"] == 2
    key = meta["manifest_sha256"]
    with pytest.raises(ValueError):
        r.restore(backup, target, "南厂", key)
    assert not target.exists()
    with pytest.raises(FileExistsError):
        r.restore(backup, station, "北厂", key)
    r.restore(backup, target, "北厂", key)
    storage.check_site(target,"北厂")
    with pytest.raises(RuntimeError):
        storage.check_site(target,"南厂")
    with r.database(target/r.FACTORS) as db:
        assert db.execute("SELECT value FROM factors ORDER BY value").fetchall() == [(1.23,), (2.34,)]
    assert not (target/"backup.json").exists()
    with pytest.raises(FileExistsError):
        r.create(station,backup,"北厂")
    with pytest.raises(ValueError):
        r.create(station,station/"nested","北厂")


@pytest.mark.parametrize("corruption", ["file","removed","extra","manifest","marker","wrong_digest"])
def test_failed_validation_never_publishes(station,tmp_path,corruption):
    backup, target = tmp_path/"backup",tmp_path/"fresh"
    key = r.create(station,backup,"北厂")["manifest_sha256"]
    if corruption=="file":
        (backup/r.FACTORS).write_bytes(b"changed")
    elif corruption=="removed":
        (backup/r.FACTORS).unlink()
    elif corruption=="extra":
        (backup/"unexpected").write_bytes(b"x")
    elif corruption=="manifest":
        (backup/"backup.json").write_text("{}", "utf8")
    elif corruption=="marker":
        (backup/".incomplete").touch()
    else:
        key = "0"*64
    with pytest.raises(ValueError):
        r.restore(backup,target,"北厂",key)
    assert not target.exists()


def test_changes_during_copy_and_incomplete_guard(station,tmp_path,monkeypatch):
    actual = r.copy_files
    def change(*args, **kwargs):
        actual(*args,**kwargs)
        with closing(sqlite3.connect(station/r.FACTORS)) as db, db:
            db.execute("UPDATE factors SET value=9")
    monkeypatch.setattr(r, "copy_files", change)
    dest = tmp_path/"backup"
    with pytest.raises(ValueError,match="变化"):
        r.create(station,dest,"北厂")
    assert (dest/".incomplete").is_file()
    monkeypatch.setenv("WATER_DATA_DIR", str(dest))
    with pytest.raises(RuntimeError):
        storage.runtime_path()


def test_scope_and_damaged_inputs(station,tmp_path):
    ignored = station/"demo"
    ignored.mkdir()
    (ignored/"example.csv").write_bytes(b"x")
    assert r.create(station,tmp_path/"ok","北厂")["files"] == 2
    (station/".env").write_text("test")
    with pytest.raises(ValueError):
        r.create(station,tmp_path/"unexpected","北厂")
    (station/".env").unlink()
    orphan = station/"incoming"/("a"*32)
    orphan.mkdir(parents=True)
    (orphan/"source.csv").write_bytes(b"x")
    with pytest.raises(ValueError,match="必要文件"):
        r.create(station,tmp_path/"orphan","北厂")


def test_cli_when_source_drive_is_unavailable(station,tmp_path):
    root = Path(__file__).resolve().parents[1]
    backup = tmp_path/"copy"
    def call(*args):
        return subprocess.run([sys.executable,"-m","app.recovery",*args,"--site","北厂"],
            cwd=root,env=dict(os.environ,WATER_DATA_DIR=str(tmp_path/"missing"),PYTHONUTF8="1"),
            capture_output=True, text=True,encoding="utf8",check=True).stdout
    key = json.loads(call("backup",station,backup))["manifest_sha256"]
    checked = json.loads(call("verify",backup,"--sha256",key))
    assert json.loads(call("restore",backup,tmp_path/"restore","--sha256",key)) == checked
