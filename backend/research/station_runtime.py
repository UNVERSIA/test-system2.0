"""Run with 64-bit Windows CPython 3.10 in a freshly extracted station directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / "runtime"
PY = ENV / "Scripts/python.exe"


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(root=ROOT):
    manifest = json.loads((root/"bundle.json").read_text("utf8"))
    actual = {}
    for folder in root.iterdir():
        if folder.name in {"runtime","work","bundle.json"}:
            continue
        for path in ([folder] if folder.is_file() else folder.rglob("*")):
            if path.is_file():
                if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                    raise RuntimeError("Unexpected link")
                actual[path.relative_to(root).as_posix()] = digest(path)
    if actual != manifest["files"]:
        raise RuntimeError("Bundle mismatch. Extract the original ZIP into a new folder.")
    return manifest["release"]


def run(*args):
    subprocess.run([str(PY), "-I", "-B", *args], cwd=ROOT/"backend", check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "verify", "serve", "demo", "drill"])
    arg = parser.parse_args().action
    if sys.version_info[:2] != (3,10) or sysconfig.get_platform() != "win-amd64" or sys.implementation.name!="cpython":
        raise SystemExit("Requires Windows x64 CPython 3.10")
    release = verify()
    print("Bundle verified:", release, flush=True)
    if arg=="verify":
        return
    temp = ROOT/"work/temp"
    temp.mkdir(parents=True,exist_ok=True)
    for key in ("TEMP","TMP","TMPDIR","JOBLIB_TEMP_FOLDER"):
        os.environ[key]=str(temp)
    os.environ["PIP_CONFIG_FILE"]=os.devnull
    ready = ENV/"installed.txt"
    if arg=="install":
        if ENV.exists():
            raise SystemExit("runtime exists. Extract into a new directory.")
        venv.create(ENV, with_pip=True)
        run("-m","pip","--isolated","--disable-pip-version-check","install","--no-cache-dir",
            "--no-index","--only-binary=:all:","--no-compile","--require-hashes",
            "--find-links",str(ROOT/"wheels"),"-r","station-win310.lock")
        run("-m","pip","check")
        run("-c","import sys;sys.path.insert(0,'.');from app.release import verify;"
            "import paho.mqtt.client,fastapi,uvicorn,pandas,openpyxl,sklearn.ensemble,requests;"
            "print('Station verified:',verify()[0])")
        ready.write_text(digest(ROOT/"bundle.json"),"ascii")
        print("Installed",release)
        return
    if not ready.exists() or ready.read_text("ascii")!=digest(ROOT/"bundle.json"):
        raise SystemExit("No completed installation for this bundle")
    if arg in ("demo","drill"):
        try:
            run(str(ROOT/"station_demo.py"), *(["--drill"] if arg=="drill" else []))
        except KeyboardInterrupt:
            pass
        return
    run("-m","uvicorn","app.station:app","--app-dir",".","--host","127.0.0.1","--port","8000","--workers","1")


if __name__=="__main__":
    main()
