from __future__ import annotations

import csv
import math
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import load_workbook


ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
CSV_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk")


def validate_file_type(path: Path) -> None:
    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("仅支持 CSV 和 XLSX；不接收 XLSM、宏或可执行文件")
    if path.suffix.lower() == ".xlsx":
        if not zipfile.is_zipfile(path):
            raise ValueError("XLSX 文件结构无效")
        with zipfile.ZipFile(path) as archive:
            names = {name.lower() for name in archive.namelist()}
            if any("vbaproject" in name or name.endswith(".bin") for name in names):
                raise ValueError("为避免宏风险，包含二进制宏部件的工作簿已拒绝")


def sheet_names(path: Path) -> list[str]:
    validate_file_type(path)
    if path.suffix.lower() == ".csv":
        return [path.stem]
    workbook = load_workbook(path, read_only=True, data_only=True, keep_vba=False)
    try:
        return list(workbook.sheetnames)
    finally:
        workbook.close()


def _read_csv(path: Path, header_rows: int) -> pd.DataFrame:
    last_error: Exception | None = None
    for encoding in CSV_ENCODINGS:
        try:
            return pd.read_csv(path, encoding=encoding, header=list(range(header_rows)), dtype=object, keep_default_na=False)
        except UnicodeDecodeError as exc:
            last_error = exc
        except csv.Error as exc:
            raise ValueError(f"CSV 结构无法解析：{exc}") from exc
    raise ValueError(f"CSV 编码无法识别，已尝试 UTF-8/GB18030/GBK：{last_error}")


def _flatten_columns(columns: list[Any], header_rows: int) -> list[str]:
    if header_rows == 1:
        return [str(column[0] if isinstance(column, tuple) else column).strip() for column in columns]
    flattened: list[str] = []
    previous: list[str] = [""] * header_rows
    for column in columns:
        values = list(column) if isinstance(column, tuple) else [column]
        values += [""] * (header_rows - len(values))
        cleaned: list[str] = []
        for level, raw in enumerate(values[:header_rows]):
            text = "" if raw is None else str(raw).strip()
            if text.startswith("Unnamed:") or text.lower() == "nan":
                text = previous[level] if level < header_rows - 1 else ""
            if text:
                previous[level] = text
            cleaned.append(text)
        flattened.append(".".join(dict.fromkeys(part for part in cleaned if part)))
    return flattened


def read_frame(path: Path, sheet_name: str | None = None, header_rows: int = 1) -> tuple[pd.DataFrame, str, list[str]]:
    validate_file_type(path)
    sheets = sheet_names(path)
    selected = sheet_name or sheets[0]
    if selected not in sheets:
        raise KeyError(f"Sheet 不存在：{selected}")
    if path.suffix.lower() == ".csv":
        frame = _read_csv(path, header_rows)
    else:
        frame = pd.read_excel(path, sheet_name=selected, header=list(range(header_rows)), dtype=object, engine="openpyxl")
    frame.columns = _flatten_columns(list(frame.columns), header_rows)
    if frame.columns.duplicated().any():
        raise ValueError("表头展开后存在重名列，请先调整源文件")
    frame = frame.dropna(how="all")
    frame = frame.loc[:, [column for column in frame.columns if column]]
    return frame, selected, sheets


def json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if hasattr(value, "item"):
        return json_value(value.item())
    return value


def preview_rows(frame: pd.DataFrame, limit: int = 12) -> list[dict[str, Any]]:
    return [{str(key): json_value(value) for key, value in row.items()} for row in frame.head(limit).to_dict(orient="records")]
