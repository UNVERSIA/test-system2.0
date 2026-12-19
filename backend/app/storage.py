"""Runtime data location. Station identity comes from the local account policy."""
import json
import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]


def runtime_path():
    raw = os.getenv("WATER_DATA_DIR")
    if raw is None:
        path = PROJECT / "data"
    else:
        path = Path(raw)
        if not path.is_absolute() or not path.is_dir():
            raise RuntimeError("WATER_DATA_DIR 必须是已存在的绝对目录")
    path = path.resolve()
    if (path / ".incomplete").exists() or (path / "backup.json").exists():
        raise RuntimeError("禁止直接使用未完成目录或备份目录")
    return path


def check_site(path, site):
    marker = path / "station.json"
    if not marker.exists() and path == (PROJECT/"data").resolve() and not os.getenv("WATER_DATA_DIR"):
        return
    if not site or not marker.is_file():
        raise RuntimeError("独立厂站数据目录必须先初始化并开启访问控制")
    if json.loads(marker.read_text("utf8")) != {"format": 1, "site": site}:
        raise RuntimeError("厂站身份与数据目录不一致")


DATA = runtime_path()
