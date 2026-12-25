"""Package only the current verified station release and pinned Windows wheels."""
from pathlib import Path
import json
import subprocess
import sys
import zipfile

from station_runtime import digest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"backend"))
from app.release import MANIFEST, verify


def package():
    release, assets = verify()
    files = {p.relative_to(ROOT).as_posix():p for p in [MANIFEST,*assets.values()]}
    tracked = set(subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0"))
    for name in json.loads(MANIFEST.read_text("utf8"))["files"]:
        if not name.startswith("/"):
            if name not in tracked:
                raise RuntimeError("Untracked runtime file: "+name)
            files[name]=ROOT/name
    for doc in ("ACCESS","GATEWAY","RECOVERY","INSPECTION","STATION","PILOT_PLAN","PILOT","MQTT","OFFLINE"):
        files[f"docs/{doc}.md"]=ROOT/f"docs/{doc}.md"
    files["station.py"]=Path(__file__).with_name("station_runtime.py")
    files["Demo.cmd"]=Path(__file__).with_name("Demo.cmd")
    files["station_demo.py"]=Path(__file__).with_name("station_demo.py")
    files["demo-outlet.json"]=ROOT/"data/demo/gateway-outlet.json"
    files["START.md"]=ROOT/"docs/START.md"
    lock=ROOT/"backend/station-win310.lock"
    files["backend/station-win310.lock"]=lock
    hashes={s.split("sha256:")[1] for s in lock.read_text("ascii").splitlines() if s}
    for wheel in (ROOT/"work/station-wheels").glob("*.whl"):
        value=digest(wheel)
        if value in hashes:
            hashes.remove(value)
            files["wheels/"+wheel.name]=wheel
    if hashes:
        raise RuntimeError("Missing pinned wheels")
    meta=dict(release=release,platform="win-amd64",python="3.10",files={k:digest(p) for k,p in files.items()})
    output=ROOT/"work"/f"station-{release}-win310.zip"
    pending=output.with_suffix(".tmp")
    with zipfile.ZipFile(pending,"w") as archive:
        archive.writestr("bundle.json",json.dumps(meta,indent=2,sort_keys=True))
        for name,path in files.items():
            archive.write(path,name,zipfile.ZIP_STORED if name.endswith(".whl") else zipfile.ZIP_DEFLATED)
    pending.replace(output)
    print(output,digest(output))


if __name__=="__main__":
    package()
