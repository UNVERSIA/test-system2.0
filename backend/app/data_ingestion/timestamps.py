from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd


class TimestampError(ValueError):
    pass


def validate_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise TimestampError(f"未知时区：{name}") from exc


def parse_timestamp(value: Any, timezone: str) -> tuple[datetime | None, str | None, bool]:
    """Return an aware UTC timestamp, an error, and whether input had no offset."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "空时间戳", False
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            parsed = pd.to_datetime(value, unit="D", origin="1899-12-30", errors="coerce")
        else:
            parsed = pd.to_datetime(value, errors="coerce")
    except (ValueError, TypeError, OverflowError):
        return None, "无法解析时间戳", False
    if pd.isna(parsed):
        return None, "无法解析时间戳", False
    timestamp = parsed.to_pydatetime() if isinstance(parsed, pd.Timestamp) else parsed
    naive = timestamp.tzinfo is None
    try:
        if naive:
            timestamp = timestamp.replace(tzinfo=validate_timezone(timezone))
        return timestamp.astimezone(ZoneInfo("UTC")), None, naive
    except (ValueError, TimestampError) as exc:
        return None, str(exc), naive
