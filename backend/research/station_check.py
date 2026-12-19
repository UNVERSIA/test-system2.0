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
        initialize(folder/"runtime", site)
        env = dict(os.environ, WATER_DATA_DIR=str(folder/"runtime"), WATER_ACCESS_FILE=str(staff), WATER_GATEWAY_DIR=str(folder),
                   STATION_TEST_KEY=password)
        env.pop("VITE_API_PROXY_TARGET", None)
        env.pop("VITE_API_BASE_URL", None)
        result = subprocess.run(["npm.cmd" if os.name=="nt" else "npm","run","test:e2e","--",
            "--config=playwright.station.ts","station.spec.ts","--trace","off"], cwd=ROOT/"frontend", env=env)
        sys.exit(result.returncode)
