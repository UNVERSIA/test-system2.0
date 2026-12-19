"""Freeze the recent outlet window as a verified long-format import."""
import csv
import io
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from math import isclose

from pydantic import BaseModel, ConfigDict, Field

from . import provenance as files
from .gateway_outlet import frame_history
from .schemas import DetectRequest, MappingRequest, NormalizedRecord
from .service import ingestion_service as service

LABELS = dict(ch4_concentration="甲烷浓度", gas_flow="气体流量",
              gas_temperature="气体温度", gas_pressure="气体压力")


class Freeze(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern="^[a-f0-9]{64}$")
    tag: str = Field(min_length=1, max_length=96)
    limit: int = Field(default=288, ge=2, le=2016, strict=True)


def freeze(collector, request, now=None):
    with collector.lock:
        if collector.error or collector.key != request.revision:
            raise ValueError("采集不可用或台账已变化")
        reg, checked = collector.register, collector.checked
        if not 0 <= ((now or datetime.now(timezone.utc))-checked).total_seconds() <= 15:
            raise ValueError("采集心跳超时")
        outlet = next((o for o in reg.outlets if request.tag in o.tags), None)
        if not outlet or not outlet.confirmed_dry_absolute:
            raise ValueError("台账未绑定或未确认出口条件")
        with closing(sqlite3.connect(collector.database, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            frames = frame_history(db, request.revision, reg, outlet, checked, request.limit)
    if len(frames) < 2 or not any(f["kg_ch4_h"] is not None for f in frames):
        raise ValueError("至少需要两个采样时刻和一组合格同步读数")
    points = {p.tag:p for p in reg.points}
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(["时间","工艺单元","测点位置","测点","指标","单位","数值","质量码",
                     "首读UTC","原质量","台账版本","检查UTC","组判定"])
    expected = []
    arrivals = {}
    for f in frames:
        for tag in outlet.tags:
            row = f["sources"].get(tag)
            if not row:
                continue
            p = points[tag]
            quality = "BAD" if f["issues"] else "GOOD"
            writer.writerow([f["stamp"],collector.units[p.unit_id],outlet.location,tag,LABELS[p.metric],
                             row["unit"],row["value"],quality,row["first_seen"],row["quality"],
                             request.revision,checked.isoformat(),"；".join(f["issues"])])
            arrivals[len(expected)+2] = (datetime.fromisoformat(row["first_seen"])
                                         if row["first_seen"] else None)
            expected.append((datetime.fromisoformat(f["stamp"]),p.unit_id,outlet.location,
                             tag,p.metric,row["unit"],quality,row["value"]))
    manifest = service.upload("gateway-"+request.revision[:10]+".csv",
                              io.BytesIO(text.getvalue().encode("utf-8-sig")))
    uid = manifest.import_id
    try:
        manifest.source_classification = "DEIDENTIFIED_DEMO" if reg.synthetic else "UNVERIFIED_UPLOAD"
        files.save_manifest(manifest)
        detected = service.detect(DetectRequest(import_id=uid))
        service.save_mapping(MappingRequest(import_id=uid,timestamp_column="时间",timezone="UTC",
                                            mappings=detected.mappings))
        service.audit(uid, gateway_times=arrivals)
        pending = json.loads((files.processed_dir(uid)/"normalized.pending.json").read_text("utf8"))
        for item, match in zip(pending, expected, strict=True):
            r = NormalizedRecord.model_validate(item)
            if ((r.timestamp,r.unit_id,r.sensor_location,r.source_tag,r.standard_tag,r.unit,r.quality_code)
                    != match[:-1] or (r.value != match[-1] and
                    (None in (r.value,match[-1]) or not isclose(r.value,match[-1],rel_tol=1e-12)))):
                raise ValueError("归档复核未通过，请核对工艺单元、位号和单位")
        service.standardize(uid,reg.site)
        return files.load_manifest(uid)
    except Exception:
        service.delete(uid)
        raise
