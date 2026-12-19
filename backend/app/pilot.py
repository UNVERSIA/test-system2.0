"""Authenticated single-station entrypoint. Configuration is supplied by the service."""
import os

if not os.environ.get("WATER_ACCESS_FILE"):
    raise RuntimeError("厂站模式必须由服务传入 WATER_ACCESS_FILE")

from .main import app

__all__ = ["app"]
