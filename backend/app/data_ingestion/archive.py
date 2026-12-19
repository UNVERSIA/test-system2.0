"""Local batch catalogue. A manifest is the commit marker for a standardized import."""
from datetime import datetime, timezone
from pathlib import Path

from . import provenance as files
from .schemas import Bookmark, ImportManifest

ARTIFACTS = ("normalized.json", "audit.json", "mapping.json")


def artifact_hashes(import_id: str, *, pending: bool = False) -> dict[str, str]:
    root = files.processed_dir(import_id)
    names = ("normalized.pending.json", "audit.json", "mapping.json") if pending else ARTIFACTS
    return {name: files.sha256_file(root / name) for name in names}


def verified_manifest(import_id: str) -> ImportManifest:
    batch = files.load_manifest(import_id)
    if batch.status != "standardized":
        raise ValueError("批次未完成标准化或已重新映射，请重新确认")
    if files.sha256_file(files.source_path(batch)) != batch.sha256:
        raise ValueError("原始文件校验失败，已阻止回放")
    if batch.revision and artifact_hashes(import_id) != batch.checksums:
        raise ValueError("回放数据、审计或映射文件校验失败，请重新导入")
    return batch


def bookmark_path(batch: ImportManifest) -> Path:
    return files.processed_dir(batch.import_id) / "bookmark.json"


def read_bookmark(batch: ImportManifest) -> Bookmark | None:
    try:
        bookmark = Bookmark.model_validate_json(bookmark_path(batch).read_bytes())
    except (FileNotFoundError, ValueError):
        return None
    if (bookmark.revision != batch.revision or
            any(t.tzinfo is None for t in (bookmark.start, bookmark.timestamp, bookmark.end)) or
            not bookmark.start <= bookmark.timestamp <= bookmark.end):
        return None
    return bookmark


def save_bookmark(batch: ImportManifest, start: datetime, end: datetime, timestamp: datetime):
    if not batch.revision:
        return
    current = files.load_manifest(batch.import_id)
    if current.status != "standardized" or current.revision != batch.revision:
        raise ValueError("批次已变更")
    bookmark = Bookmark(revision=batch.revision, start=start, end=end, timestamp=timestamp,
                        saved_at=datetime.now(timezone.utc))
    files.atomic_json(bookmark_path(batch), bookmark.model_dump(mode="json"))


def catalogue(site: str | None = None):
    entries = []
    unreadable = 0
    for path in files.PROCESSED.glob("*/manifest.json"):
        try:
            batch = files.load_manifest(path.parent.name)
            if batch.status != "standardized" or (site and site != batch.site):
                continue
            entry = batch.model_dump(include={
                "site", "import_id", "original_filename", "imported_at", "source_classification",
                "audit_grade", "first_sample", "last_sample", "record_count", "revision",
            })
            entry["bookmark"] = read_bookmark(batch)
            entries.append(entry)
        except (OSError, KeyError, ValueError):
            unreadable += 1
    entries.sort(key=lambda row: row["imported_at"].timestamp(), reverse=True)
    return {"items": entries, "unreadable": unreadable}
