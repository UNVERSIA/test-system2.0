"""Project-local command launcher. No persistent environment modifications."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
FRONT = ROOT / "frontend"
NPM = "npm.cmd" if os.name == "nt" else "npm"


def configure():
    for folder, keys in {
        "temp": ("TEMP", "TMP", "TMPDIR"),
        "npm-cache": ("npm_config_cache",),
        "pip-cache": ("PIP_CACHE_DIR",),
        "mpl-cache": ("MPLCONFIGDIR",),
        "joblib": ("JOBLIB_TEMP_FOLDER",),
        "browsers": ("PLAYWRIGHT_BROWSERS_PATH",),
    }.items():
        path = ROOT / "work" / folder
        path.mkdir(parents=True, exist_ok=True)
        for key in keys:
            os.environ[key] = str(path)
    tempfile.tempdir = None


def check():
    paths = {"root": ROOT, "data": Path(os.getenv("WATER_DATA_DIR", ROOT / "data")),
             "python temp": Path(tempfile.gettempdir())}
    for label, cmd in {
        "node temp": ["node", "--import", "./project-env.mjs", "-p", "require('os').tmpdir()"],
        "npm cache": [NPM, "config", "get", "cache"],
        "pip cache": [sys.executable, "-m", "pip", "cache", "dir"],
    }.items():
        paths[label] = Path(subprocess.check_output(cmd, cwd=FRONT, text=True).strip())
    for label, path in paths.items():
        print(label, path.resolve())
        if path.resolve().anchor.lower() != ROOT.anchor.lower():
            raise SystemExit("Different volume: " + label)
    with tempfile.NamedTemporaryFile() as f:
        assert Path(f.name).resolve().parent == (ROOT / "work/temp").resolve()


if __name__ == "__main__":
    actions = {
        "dev": (FRONT, [NPM, "run", "dev"]),
        "build": (FRONT, [NPM, "run", "build"]),
        "unit": (FRONT, [NPM, "test"]),
        "browser": (FRONT, [NPM, "run", "test:e2e", "--", "--trace", "off"]),
        "backend": (ROOT, [sys.executable, "-m", "pytest", "-q"]),
        "station-check": (ROOT, [sys.executable, "backend/research/station_check.py"]),
    }
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", *actions])
    action = parser.parse_args().action
    configure()
    if action == "check":
        check()
    else:
        cwd, cmd = actions[action]
        sys.exit(subprocess.call(cmd, cwd=cwd))
