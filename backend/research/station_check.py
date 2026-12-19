"""Run protected browser flow using synthetic inputs and ephemeral staff accounts."""
import json
import os
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.access import Policy, enroll, ROLES
from app.recovery import initialize


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--installed", type=Path, help="Run the installed offline package instead of building")
    installed = parser.parse_args().installed
    if installed:
        installed = installed.resolve(strict=True)
        subprocess.run([sys.executable, "-I", "-B", "station.py", "verify"], cwd=installed, check=True)
    else:
        subprocess.run([sys.executable, str(ROOT / "backend/app/release.py")], check=True)
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work, prefix="station-test-") as d:
        folder = Path(d)
        site = "寻清问碳 · 联调站 " + secrets.token_hex(3)
        password = secrets.token_urlsafe(24)
        staff = folder / "accounts.json"
        staff.write_text(Policy(site=site, users=[enroll(r, r, password) for r in ROLES]).model_dump_json(), "utf8")
        register = json.loads((ROOT / "data/demo/gateway-register.json").read_text("utf8"))
        register["site"] = site
        (folder/"register.json").write_text(json.dumps(register), "utf8")
        (folder/"latest.csv").write_text("tag,timestamp,value,unit,quality\nGAS-01,"+
            datetime.now(timezone.utc).isoformat()+",1800,ppm,BAD\n", "utf8")
        for point in register["points"]:
            point["max_age_s"] = 3600
        (folder/"preflight-register.json").write_text(json.dumps(register),"utf8")
        initialize(folder/"runtime", site)
        env = dict(os.environ, WATER_DATA_DIR=str(folder/"runtime"), WATER_ACCESS_FILE=str(staff), WATER_GATEWAY_DIR=str(folder),
                   STATION_TEST_KEY=password)
        env.pop("STATION_INSTALL_DIR", None)
        if installed:
            env["STATION_INSTALL_DIR"] = str(installed)
        env.pop("VITE_API_PROXY_TARGET", None)
        env.pop("VITE_API_BASE_URL", None)
        result = subprocess.run(["npm.cmd" if os.name=="nt" else "npm","run","test:e2e","--",
            "--config=playwright.station.ts","station.spec.ts","--trace","off"], cwd=ROOT/"frontend", env=env)
        if installed and not result.returncode:
            import sqlite3
            from contextlib import closing

            inputs = folder/"sample"
            inputs.mkdir()
            (inputs/"register.json").write_bytes((folder/"preflight-register.json").read_bytes())
            (inputs/"latest.csv").write_bytes((folder/"latest.csv").read_bytes())
            report = folder/"cli.json"
            command = [str(installed/"runtime/Scripts/python.exe"), "-B", "-m",
                       "app.data_ingestion.preflight", str(inputs), "--site", site, "--output", str(report)]
            assert subprocess.run(command,cwd=installed/"backend",env=env).returncode == 1
            def normalize(path):
                data = json.loads(path.read_text("utf8"))
                data.pop("checked")
                return data
            assert normalize(report) == normalize(folder/"web.json")
            print("Installed preflight matches the browser report")
            def maintenance(*args):
                command = [str(installed/"runtime/Scripts/python.exe"), "-B", "-X", "utf8",
                           "-m", "app.recovery", *args, "--site", site]
                return json.loads(subprocess.check_output(command, cwd=installed/"backend", env=env))

            original, backup, restored = (folder/s for s in ("runtime","copy","restored"))
            info = maintenance("backup", original, backup)
            expected = info["manifest_sha256"]
            checked = maintenance("verify", backup, "--sha256", expected)
            rebuilt = maintenance("restore", backup, restored, "--sha256", expected)
            assert checked == rebuilt and checked["tables"]["reviews"] == 2

            def history(path):
                with closing(sqlite3.connect(path/"processed/gateway/monitor.sqlite3")) as db:
                    return db.execute("SELECT event_id,action,author,note FROM reviews ORDER BY rowid").fetchall()
            assert history(original) == history(restored)
            print("Offline restore verified:", checked["tables"])
        sys.exit(result.returncode)
