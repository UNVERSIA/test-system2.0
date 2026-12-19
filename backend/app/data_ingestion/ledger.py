"""Versioned interval totals and effluent peaks, linked to a gas batch."""
import csv
import hashlib
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from io import StringIO

from . import archive, provenance
from .. import storage

MAX_BYTES = 4 * 1024 * 1024
HEADER = "厂站,处理边界,台账来源,开始时间,结束时间,质量码,水量_m3,电耗_kWh,费用_元,出水COD峰值_mgL,出水氨氮峰值_mgL,出水总氮峰值_mgL,出水总磷峰值_mgL"
TOTALS = ("volume", "energy", "cost")
PEAKS = ("cod", "nh3", "tn", "tp")
KEYS = TOTALS + PEAKS


def timestamp(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-](?:0[0-9]|1[0-4]):[0-5][0-9])", value):
        raise ValueError
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def parse(raw, site):
    if not site or site == "未分配":
        raise ValueError("请先在标准化时指定厂站")
    if len(raw) > MAX_BYTES:
        raise ValueError("台账不能超过 4 MiB")
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != HEADER.split(","):
            raise ValueError("表头或单位不符，请使用运行台账模板")
        rows = []
        for fields in reader:
            n = reader.line_num
            if len(fields) != 13 or any(len(x)>120 or not x.isprintable() for x in fields):
                raise ValueError(f"台账第 {n} 行格式异常")
            station, boundary, source, a, b, quality, *values = (x.strip() for x in fields)
            if not site or station != site:
                raise ValueError(f"台账第 {n} 行与批次厂站不一致")
            if not boundary or not source or (rows and boundary != rows[0]["boundary"]):
                raise ValueError(f"台账第 {n} 行处理边界不一致或缺少来源")
            try:
                start, end = timestamp(a), timestamp(b)
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"台账第 {n} 行须使用带时区的起止时间") from exc
            if end <= start:
                raise ValueError(f"台账第 {n} 行时段无效")
            if quality not in {"GOOD", "BAD", "UNCERTAIN"}:
                raise ValueError(f"台账第 {n} 行质量码无效")
            measures = {}
            for key, value in zip(KEYS, values):
                if value and (not re.fullmatch(r"[0-9]{1,11}(?:\.[0-9]{1,9})?", value) or Decimal(value)>10**10):
                    raise ValueError(f"台账第 {n} 行 {key} 必须为非负数或留空")
                measures[key] = Decimal(value) if value else None
            rows.append(dict(line=n, start=start, end=end, source=source, boundary=boundary,
                             quality=quality, measures=measures))
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("请使用 UTF-8 编码的运行台账 CSV") from exc
    if not rows:
        raise ValueError("台账没有记录")
    rows.sort(key=lambda r:r["start"])
    for prev, row in zip(rows,rows[1:]):
        if prev["end"] > row["start"]:
            raise ValueError(f"台账第 {prev['line']} 和 {row['line']} 行重复或重叠")
    return rows


def prefix(revision):
    return "ledger-" + provenance.validate_import_id(revision) + "-"


def describe(rows, digest):
    return dict(sha256=digest, boundary=rows[0]["boundary"], count=len(rows),
                start=rows[0]["start"], end=rows[-1]["end"],
                flagged=sum(r["quality"]!="GOOD" or None in r["measures"].values() for r in rows))


def check_station(batch):
    try:
        storage.check_site(storage.DATA, batch.site)
    except (RuntimeError, OSError, ValueError) as exc:
        raise ValueError("批次与当前厂站身份不一致或无法核实，禁止使用台账") from exc


def load(batch, digest):
    check_station(batch)
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("台账版本无效")
    path = provenance.processed_dir(batch.import_id)/(prefix(batch.revision)+digest+".csv")
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES:
        raise ValueError("当前批次版本未找到有效台账，请重新关联")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("台账校验失败，停止比较")
    rows = parse(raw, batch.site)
    return describe(rows, digest), rows


def attach(uid, revision, raw=None):
    batch = archive.verified_manifest(uid)
    if not revision or batch.revision != revision:
        raise ValueError("批次版本已变化，请刷新")
    check_station(batch)
    folder = provenance.processed_dir(uid)
    head = prefix(revision)
    if raw is None:
        return [load(batch, p.stem[len(head):])[0] for p in sorted(folder.glob(head+"*.csv"))]
    rows = parse(raw, batch.site)
    digest = hashlib.sha256(raw).hexdigest()
    dest = folder/(head+digest+".csv")
    if not dest.exists():
        temp = folder/(uuid.uuid4().hex+".tmp")
        try:
            with temp.open("xb") as f:
                f.write(raw)
            temp.replace(dest)
        finally:
            temp.unlink(missing_ok=True)
    return load(batch, digest)[0]


def aggregate(rows, start, end):
    selected = [r for r in rows if r["start"] < end and r["end"] > start]
    reasons = []
    if not selected or selected[0]["start"] != start or selected[-1]["end"] != end or any(
            a["end"] != b["start"] for a,b in zip(selected,selected[1:])):
        reasons.append("台账缺段或边界不齐，禁止按比例拆分")
    bad = [r["line"] for r in selected if r["quality"] != "GOOD"]
    if bad:
        reasons.append(f"台账质量异常，首个异常行 {bad[0]}")
    values = {}
    peaks = {}
    for key in KEYS:
        if reasons or any(r["measures"][key] is None for r in selected):
            values[key] = None
            continue
        if key in TOTALS:
            amount = sum(r["measures"][key] for r in selected)
        else:
            peak = max(selected, key=lambda r:r["measures"][key])
            amount = peak["measures"][key]
            peaks[key] = peak["line"]
        if amount > 10**10:
            raise ValueError("时段总量超出比较范围")
        values[key] = float(amount)
    trace = dict(lines=[r["line"] for r in selected], peak_lines=peaks,
                 sources=sorted(set(r["source"] for r in selected)), values=values)
    return values, trace, reasons
