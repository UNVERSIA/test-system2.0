"""Authenticated single-station entrypoint. Configuration is supplied by the service."""
import os

if not os.environ.get("WATER_ACCESS_FILE"):
    raise RuntimeError("厂站模式必须由服务传入 WATER_ACCESS_FILE")

if not os.environ.get("WATER_DATA_DIR"):
    raise RuntimeError("厂站模式必须由服务传入 WATER_DATA_DIR")

from .storage import DATA, PROJECT
if DATA == (PROJECT/"data").resolve():
    raise RuntimeError("厂站模式须独立于开发数据目录")

from .main import app

__all__ = ["app"]
