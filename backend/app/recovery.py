"""Offline station backup and restore. Only new destination directories are accepted."""
import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import stat
from contextlib import closing, ExitStack
from datetime import datetime, timezone
from pathlib import Path

from .data_ingestion.schemas import Bookmark, ImportManifest, MappingRequest, QualityReport

FACTORS = "carbon_factors.db"
GATEWAY = "processed/gateway/monitor.sqlite3"
TABLES = {FACTORS: ("factors", "factor_history"), GATEWAY: ("readings", "events", "reviews")}
BATCH = r"[a-f0-9]{32}"
PATTERNS = [
    rf"incoming/{BATCH}/source\.(csv|xlsx)",
    rf"quarantine/{BATCH}/rows\.(csv|json)",
    rf"processed/{BATCH}/(manifest|mapping|normalized|normalized\.pending|audit|bookmark)\.json",
    rf"processed/{BATCH}/ledger-{BATCH}-[0-9a-f]{{64}}\.csv",
    rf"processed/{BATCH}/(normalized\.csv|audit\.md|audit\.html)",
    r"mappings/runtime/[\w.-]{1,80}\.json",
]


class RecoveryError(ValueError):
    pass


def check(ok, message):
    if not ok:
        raise RecoveryError(message)


def plain(path):
    info = path.lstat()
    check(not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024),
          "不接受链接或重解析点")
    check(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode), "仅支持普通文件和目录")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def identity(site):
    check(site and site == site.strip() and len(site) <= 96, "厂站名称无效")
    return {"format": 1, "site": site}


def begin(dest, source=None):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("目标目录已存在")
    path = dest.resolve()
    if source:
        root = source.resolve()
        check(root != path and root not in path.parents, "目标不能位于源目录内")
    path.mkdir(exist_ok=False)
    (path/".incomplete").touch(exist_ok=False)
    return path


def initialize(dest, site):
    marker = identity(site)
    root = begin(dest)
    write_json(root/"station.json", marker)
    (root/".incomplete").unlink()
    return marker


def collect(root, *, live=False, partial=False):
    plain(root)
    result = {}
    def visit(path):
        plain(path)
        if path.is_dir():
            for item in path.iterdir():
                visit(item)
            return
        name = path.relative_to(root).as_posix()
        if name == ".incomplete" and partial:
            return
        if name == "backup.json" and not live:
            return
        if live and name in {db+suffix for db in TABLES for suffix in ("-wal", "-shm")}:
            return
        check(name in TABLES or name == "station.json" or any(re.fullmatch(p, name) for p in PATTERNS),
              "数据区存在不支持的文件或未完成写入，请检查后重试")
        result[name] = path
    for item in root.iterdir():
        if live and item.name in {"demo", "templates", "simulated_data.csv", "simulated_data_monthly.csv"}:
            continue
        if live and item.name == "mappings":
            plain(item)
            for folder in item.iterdir():
                if folder.name == "runtime":
                    visit(folder)
            continue
        visit(item)
    return result


def database(path):
    return closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=3))


def summary(files):
    report = dict(imports=0, standardized=0, records=0, bookmarks=0, tables={})
    ids = {name.split("/")[1] for name in files if name.split("/")[0] in
           {"incoming","processed","quarantine"} and name != GATEWAY}
    for uid in sorted(ids):
        folder = f"processed/{uid}/"
        def load(name, model):
            check(folder+name in files, "批次缺少必要文件")
            return model.model_validate_json(files[folder+name].read_bytes())
        batch = load("manifest.json", ImportManifest)
        check(batch.import_id == uid and batch.stored_filename in {"source.csv","source.xlsx"},
              "批次清单身份不符")
        original = files.get(f"incoming/{uid}/{batch.stored_filename}")
        check(original and original.stat().st_size == batch.size_bytes and
              digest(original) == batch.sha256, "原始文件缺失或校验失败")
        for name, path in files.items():
            if name.startswith(folder+"ledger-"):
                check(digest(path) == path.stem.split("-")[-1], "运行台账校验失败")
        report["imports"] += 1
        if batch.status in {"mapped","audited","standardized"}:
            check(load("mapping.json", MappingRequest).import_id == uid, "映射身份不符")
        if batch.status not in {"audited","standardized"}:
            continue
        audit = load("audit.json", QualityReport)
        check(audit.import_id == uid, "审计身份不符")
        required = dict(batch.audit_checksums)
        check(set(required) == {"normalized.pending.json","audit.json","mapping.json"},
              "缺少审计版本校验值")
        if batch.status == "standardized":
            check(batch.revision and set(batch.checksums) == {"normalized.json","audit.json","mapping.json"},
                  "缺少标准化版本校验值")
            check(batch.record_count == audit.normalized_records, "标准化记录数与审计不符")
            report["standardized"] += 1
            report["records"] += batch.record_count
            if folder+"bookmark.json" in files:
                bookmark = load("bookmark.json", Bookmark)
                if bookmark.revision == batch.revision:
                    check(all(t.tzinfo for t in (bookmark.start,bookmark.timestamp,bookmark.end))
                          and bookmark.start <= bookmark.timestamp <= bookmark.end, "回放书签时间无效")
                    report["bookmarks"] += 1
        for name, expected in [*required.items(), *(batch.checksums.items() if batch.status=="standardized" else [])]:
            check(folder+name in files and digest(files[folder+name]) == expected, "批次产物校验失败")
    for name, tables in TABLES.items():
        if name not in files:
            continue
        with database(files[name]) as db:
            check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "数据库完整性异常")
            check(not db.execute("PRAGMA foreign_key_check").fetchone(), "数据库关联异常")
            for table in tables:
                report["tables"][table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            if name == GATEWAY:
                check(not db.execute("""SELECT 1 FROM reviews WHERE action='close' AND event_id
                      NOT IN (SELECT event_id FROM reviews WHERE action='ack') LIMIT 1""").fetchone(),
                      "存在未签收的办结记录")
    return report


def inventory(files):
    return {name: dict(size=path.stat().st_size, sha256=digest(path)) for name,path in files.items()}


def copy_files(files, root, snapshot=False):
    for name,path in files.items():
        target = root/name
        target.parent.mkdir(parents=True, exist_ok=True)
        if snapshot and name in TABLES:
            with database(path) as source, closing(sqlite3.connect(target)) as dest:
                source.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
        else:
            with path.open("rb") as inp, target.open("xb") as out:
                shutil.copyfileobj(inp, out, length=1024*1024)


def create(source, dest, site):
    plain(source)
    source = source.resolve(strict=True)
    files = collect(source, live=True)
    marker = identity(site)
    if "station.json" in files:
        check(json.loads(files["station.json"].read_text("utf8")) == marker, "源目录厂站不符")
    check(FACTORS in files, "缺少因子库，请确认数据目录已初始化")
    with ExitStack() as stack:
        readers = [stack.enter_context(database(files[name])) for name in TABLES if name in files]
        def versions():
            return [conn.execute("PRAGMA data_version").fetchone()[0] for conn in readers]
        start = versions()
        before = inventory(files)
        report = summary(files)
        root = begin(dest, source)
        copy_files(files, root, snapshot=True)
        if "station.json" not in files:
            write_json(root/"station.json", marker)
        copied = collect(root, partial=True)
        items = inventory(copied)
        check(before == inventory(collect(source, live=True)) and start == versions(),
              "备份期间源文件发生变化")
    check(all(name in TABLES or items[name] == info for name,info in before.items()),
          "备份副本与原始文件不一致")
    check(summary(copied) == report, "数据库或批次统计不一致")
    meta = dict(**marker, created=datetime.now(timezone.utc).isoformat(), files=items, summary=report)
    write_json(root/"backup.json", meta)
    (root/".incomplete").unlink()
    return dict(**report, files=len(items), manifest_sha256=digest(root/"backup.json"))


def validate(source, site, expected):
    plain(source)
    root = source.resolve(strict=True)
    files = collect(root)
    check(digest(root/"backup.json") == expected, "备份清单摘要不一致")
    manifest = json.loads((root/"backup.json").read_text("utf8"))
    marker = identity(site)
    check(all(manifest[k] == v for k,v in marker.items()) and "station.json" in files
          and json.loads(files["station.json"].read_text("utf8")) == marker, "备份厂站不符")
    check(FACTORS in files and inventory(files) == manifest["files"], "备份文件列表或内容发生变化")
    check(summary(files) == manifest["summary"], "备份记录统计不符")
    return manifest, files


def restore(source, dest, site, expected):
    manifest, files = validate(source, site, expected)
    root = begin(dest, source)
    copy_files(files, root)
    copied = collect(root, partial=True)
    check(inventory(copied) == manifest["files"] and summary(copied) == manifest["summary"],
          "恢复后的文件或记录与备份不一致")
    (root/".incomplete").unlink()
    return manifest["summary"]


def main():
    parser = argparse.ArgumentParser(description="单厂数据离线维护，先停服务，目标目录须不存在")
    parser.add_argument("operation", choices=["init","backup","verify","restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, nargs="?")
    parser.add_argument("--site", required=True)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    op, src, dst, site = args.operation, args.source, args.destination, args.site
    if (op in {"backup","restore"}) != bool(dst):
        parser.error("backup 和 restore 需要目标目录，init 和 verify 只接受一个目录")
    if op in {"restore","verify"} and not args.sha256:
        parser.error("请提供备份时另行保存的 --sha256")
    try:
        if op == "init":
            result = initialize(src, site)
        elif op == "backup":
            result = create(src, dst, site)
        elif op == "verify":
            result = validate(src, site, args.sha256)[0]["summary"]
        else:
            result = restore(src, dst, site, args.sha256)
    except RecoveryError as exc:
        raise SystemExit(f"操作未完成。{exc}。禁止启用未完成目录") from None
    except FileExistsError:
        raise SystemExit("目标已存在，请改用新的空路径") from None
    except (KeyError, ValueError, OSError, sqlite3.Error, TypeError) as exc:
        raise SystemExit(f"操作未完成，禁止启用未完成目录。{type(exc).__name__}") from None
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
