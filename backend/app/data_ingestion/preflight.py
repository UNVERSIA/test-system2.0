"""Read-only gateway readiness report. No collector, database or control operations."""
import csv
import hashlib
import io
from datetime import datetime, timezone
from pydantic import ValidationError

from app.data_ingestion import monitor, gas, gateway_outlet

LIMIT = 1024 * 1024
REASONS = {"unit":"单位与登记不符", "quality":"质量码不是 GOOD", "missing":"数值为空",
           "invalid":"数值无效或超出范围", "stale":"采样已超过时效", "absent":"快照缺少该位号"}


def inspect(register, snapshot, units, site=None, now=None):
    now = now or datetime.now(timezone.utc)
    result = dict(schema="gateway-readiness-v1", checked=now.isoformat(), readable=False,
                  registered=0, usable=0, issues=[], issue_count=0, outlets=[], points=[])

    def issue(kind, where, message):
        result["issue_count"] += 1
        entry = dict(kind=kind, where=where, message=message)
        if len(result["issues"]) < 300:
            result["issues"].append(entry)
        # Preserve a blocking error even if the list filled with earlier warnings.
        elif kind=="block" and result["issues"][-1]["kind"]!="block":
            result["issues"][-1]=entry

    if max(len(register), len(snapshot)) > LIMIT:
        issue("block", "文件", "每个文件上限 1 MiB")
        return result
    try:
        reg = monitor.Register.model_validate_json(register.decode("utf-8-sig"))
    except UnicodeError:
        issue("block","台账","请使用 UTF-8 编码")
        return result
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            path = ".".join(map(str,error["loc"]))[:120]
            message = {"json_invalid":"JSON 格式错误", "missing":"缺少必填字段",
                       "extra_forbidden":"台账含未定义字段", "value_error":"核对指标名、单位及变化阈值",
                       "too_short":"条目不足，请检查测点和四表配置"}.get(error["type"],"字段类型、长度或范围错误")
            issue("block","台账 "+path,message)
        return result
    if (not site and not reg.synthetic) or (site and site!=reg.site):
        issue("block","厂站","开发模式仅接受合成台账，厂站模式须与授权站名一致")
        return result
    result.update(site=reg.site,synthetic=reg.synthetic,registered=len(reg.points),
                  register_sha256=hashlib.sha256(register).hexdigest(),
                  snapshot_sha256=hashlib.sha256(snapshot).hexdigest())
    points = {}
    for p in reg.points:
        if p.tag in points:
            issue("block",p.tag,"台账位号重复")
        if p.unit_id not in units:
            issue("block",p.tag,"工艺单元不在当前厂区配置中")
        points[p.tag] = p
    try:
        gateway_outlet.validate_outlets(reg.outlets,points)
    except ValueError as exc:
        message = {"Unknown or reused outlet tag":"出口位号未登记或被多个出口复用",
                   "Shadow trial requires a confirmed outlet":"试预测需要先确认出口工况",
                   "Duplicate outlet":"同一单元出口重名"}.get(str(exc),"每个出口需同一单元的气相甲烷、工况气量、气温和绝压各一项")
        issue("block","出口台账",message)
    if result["issue_count"]:
        return result
    rows, seen = {}, set()
    try:
        reader = csv.reader(io.StringIO(snapshot.decode("utf-8-sig"),newline=""),strict=True)
        if next(reader,None)!=monitor.COLUMNS:
            issue("block","表头","应为 "+",".join(monitor.COLUMNS))
            return result
        for cells in reader:
            line = f"CSV 第 {reader.line_num} 行"
            if len(cells)!=len(monitor.COLUMNS):
                issue("block",line,"应有五列")
                continue
            tag = cells[0].strip()
            if tag not in points:
                issue("block",line,"位号未登记")
                continue
            if tag in seen:
                issue("block",line,tag+" 重复出现")
                continue
            seen.add(tag)
            if len(cells[-1].strip())>32:
                issue("block",line,tag+" 质量码超过 32 字符")
                continue
            # Reuse the live parser, including all conversion and timezone rules.
            buf = io.StringIO(newline="")
            csv.writer(buf).writerows([monitor.COLUMNS,cells])
            try:
                rows.update(monitor.parse_snapshot(buf.getvalue().encode(),points,now))
            except (ValueError, OverflowError, csv.Error):
                issue("block",line,tag+" 时间应为带时区的 ISO 8601，且不能晚于检查时间")
                continue
            point = points[tag]
            reason = rows[tag][-1]
            if reason!="good":
                message = REASONS[reason]
                if reason=="unit":
                    message += "，应为 "+point.unit
                issue("point",line+" · "+tag,message)
            if monitor.point_state(point,rows[tag],now)["reason"]=="stale":
                issue("point",line+" · "+tag,f"采样超过 {point.max_age_s} 秒")
    except (UnicodeError,csv.Error):
        issue("block","快照","检查 UTF-8 编码、字段长度与 CSV 引号")
        return result
    if not seen:
        issue("block","快照","无已登记位号记录")
    try:
        result["readable"] = monitor.parse_snapshot(snapshot,points,now)==rows
    except (ValueError,OverflowError,csv.Error):
        pass
    good = set()
    for p in reg.points:
        if p.tag not in seen:
            issue("point",p.tag,REASONS["absent"])
        state = monitor.point_state(p,rows.get(p.tag),now)
        reason = state["reason"] if p.tag in rows or p.tag not in seen else "format"
        if reason=="good":
            good.add(p.tag)
        result["points"].append(dict(tag=p.tag,name=p.name,metric=p.metric,unit=p.unit,
                                     timestamp=state["timestamp"],reason=reason))
    result["usable"] = len(good) if result["readable"] else 0
    if not reg.outlets:
        missing = [name for key,(name,_) in gas.FIELDS.items() if not any(p.metric==key for p in reg.points)]
        issue("outlet","四表核算","未配置同一出口组合"+("，台账缺少"+"、".join(missing) if missing else ""))
    for outlet in reg.outlets:
        errors = []
        if not result["readable"]:
            errors.append("快照整体未通过")
        elif not set(outlet.tags)<=good:
            errors.append("不可用位号 "+"、".join(t for t in outlet.tags if t not in good))
        elif len({rows[t][0] for t in outlet.tags})!=1:
            errors.append("四项采样时刻不同")
        else:
            frame = {t:dict(tag=t,stamp=rows[t][0],value=rows[t][1],unit=rows[t][2],
                            quality=rows[t][3],first_seen=now.isoformat()) for t in outlet.tags}
            errors = gateway_outlet.evaluate_frame(outlet,points,frame)["issues"]
        for message in errors:
            issue("outlet",outlet.location,message)
        result["outlets"].append(dict(location=outlet.location,unit_id=points[outlet.tags[0]].unit_id,
                                      ready=not errors,tags=outlet.tags,issues=errors))
    return result


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    cli = argparse.ArgumentParser(description="离线检查 register.json 和 latest.csv")
    cli.add_argument("folder",type=Path)
    cli.add_argument("--site",help="预期厂站全名。省略时仅检查合成台账")
    cli.add_argument("--output",required=True,type=Path)
    args = cli.parse_args()
    config = Path(monitor.__file__).resolve().parents[1]/"simulation/config/demo_plant.json"
    units = {u["id"] for u in json.loads(config.read_text("utf8"))["units"]}
    def read(name):
        with (args.folder/name).open("rb") as stream:
            return stream.read(LIMIT+1)
    report = inspect(read("register.json"),read("latest.csv"),units,args.site)
    with args.output.open("x",encoding="utf8") as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    print("readable:",report["readable"],"issues:",report["issue_count"])
    raise SystemExit(2 if not report["readable"] else int(bool(report["issue_count"])))
