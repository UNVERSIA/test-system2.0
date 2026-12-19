"""Build and verify a matched UI and Python source snapshot for a single station."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "frontend/station-build"
MANIFEST = BUILD / "release.json"


MODULES = ("carbon_calculator", "coze_api", "data_simulator", "factor_database",
           "game_levels", "lstm_predictor", "optimization_engine")
CONFIG = "backend/app/simulation/config/demo_plant.json"


def snapshot(web, root=ROOT):
    files = {}
    for path in web.rglob("*"):
        if path.is_file():
            key = path.relative_to(web).as_posix()
            if path.is_symlink() or not path.resolve().is_relative_to(web.resolve()):
                raise RuntimeError("静态目录不允许外部文件")
            if key not in {"index.html", "favicon.svg"} and not key.startswith("assets/"):
                raise RuntimeError("静态目录包含预期之外的文件")
            files["/" + key] = hashlib.sha256(path.read_bytes()).hexdigest()
    if "/index.html" not in files or not any(k.endswith(".js") for k in files):
        raise RuntimeError("厂站前端未构建或缺失")
    sources = list((root / "backend/app").rglob("*.py"))
    sources.extend(root / "GitHub" / (name+".py") for name in MODULES)
    sources.append(root / CONFIG)
    for path in sources:
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise RuntimeError("厂站运行文件缺失或路径异常")
        files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def verify(manifest=MANIFEST, root=ROOT):
    record = json.loads(manifest.read_text("utf8"))
    name = record["directory"]
    if len(name) != 32 or any(c not in "0123456789abcdef" for c in name):
        raise RuntimeError("无效的发布目录")
    web = manifest.parent / name
    if web.resolve().parent != manifest.parent.resolve():
        raise RuntimeError("发布目录超出范围")
    files = record["files"]
    if files != snapshot(web, root):
        raise RuntimeError("厂站版本不匹配，请核对发布文件并重新构建")
    release = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:12]
    return release, {key: web / key[1:] for key in files if key.startswith("/")}


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    web = BUILD / uuid4().hex
    pending = BUILD / (web.name + ".json")
    subprocess.run(["npm.cmd" if os.name == "nt" else "npm", "run", "build", "--",
                    "--mode", "station", "--outDir", "station-build/" + web.name],
                   cwd=ROOT / "frontend", check=True)
    pending.write_text(json.dumps({"directory": web.name, "files": snapshot(web)},
                                  sort_keys=True, indent=2), "utf8")
    version, _ = verify(pending)
    pending.replace(MANIFEST)
    print("Station build", version)
