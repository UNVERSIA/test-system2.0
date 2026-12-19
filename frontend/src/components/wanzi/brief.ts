import type {PlantState} from "../../stores/virtualPlant"
import {isHeld,reading} from "../virtual-plant/reading"

export type GatewayPoint={
  tag:string;area:string;name:string;unit_id:string;value:number|null;unit:string;metric:string
  quality:string;reason:string;review:boolean;timestamp:string|null;max_age_s:number;age_s:number|null
}
export interface Evidence{
  id:string;unitId:string;area:string;tag:string;name:string;metric:string
  value:string;sample:string;reason:string;quality:string;source:string
  issue:boolean;sensorId?:string
}
export interface Brief {
  kind:"demo"|"replay"|"gateway";site:string;stamp:string;source:string;items:Evidence[]
}
const reasons:Record<string,string>={missing:"空值",absent:"本批缺报",stale:"过期",unit:"单位不符",quality:"质量异常",invalid:"数值异常"}
export function gatewayBrief(data:{status:string;points:GatewayPoint[];site?:string;checked?:string;revision?:string;synthetic?:boolean}):Brief|null{
  if(data.status!=="connected"||!data.checked)return null
  const items=data.points.map(p=>{
    const issue=p.review||p.reason!=="good"||p.value==null
    const reason=p.reason!=="good"?(reasons[p.reason]||"状态待核实"):p.value==null?"空值":p.review?"甲烷变化达到复核值":"有效"
    return {id:p.tag,unitId:p.unit_id,tag:p.tag,name:p.name,area:p.area,metric:p.metric,
      value:p.value==null?"—":reading(p.value)+" "+p.unit,sample:p.timestamp||"无采样时间",quality:p.quality,
      source:p.age_s==null?"无采样时间":"采样距检查 "+p.age_s+" 秒，时限 "+p.max_age_s+" 秒",reason,issue}
  })
  return {kind:"gateway",site:data.site||"未命名厂站",stamp:data.checked,
    source:(data.synthetic?"合成联调数据":"网关记录 · 来源待核实")+" · 台账 "+(data.revision||"未知"),items}
}
export function plantBrief(frame:PlantState):Brief|null{
  const replay=frame.replay
  if(frame.data_mode!=="DEMO"&&(frame.data_mode!=="UPLOADED"||!replay||!frame.timestamp))return null
  const demo=frame.data_mode==="DEMO"
  const stamp=demo?"T + "+frame.simulation_minute+" min":frame.timestamp!
  const items:Evidence[]=[]
  for(const a of frame.alarms){
    const u=frame.units.find(u=>u.unit_id===a.unit_id)
    items.push({id:"alert:"+a.id,unitId:u?.unit_id||"",area:u?.name||"全厂",tag:"",name:a.message,metric:"alarm",
      value:a.severity==="critical"?"严重":a.severity==="warning"?"预警":"提示",
      sample:a.timestamp||"T + "+a.simulation_minute+" min",source:"告警 "+a.id,quality:"",reason:"当前告警",issue:true})
  }
  for(const u of frame.units){
    if(demo){
      const value=u.methane_mg_l
      items.push({id:u.unit_id,unitId:u.unit_id,area:u.name,name:"水中甲烷",tag:"",metric:"methane",
        value:value==null?"—":reading(value)+" mg/L",quality:"示范",reason:value==null?"缺测":"模拟值",
        source:"仿真单元 "+u.unit_id,sample:stamp,issue:value==null})
      continue
    }
    for(const s of u.sensors){
      const reasons:string[]=[]
      if(s.value==null)reasons.push("缺测")
      if(!s.sampled_at||!Number.isFinite(Date.parse(s.sampled_at)))reasons.push("无有效时间")
      else if(isHeld(s.sampled_at,stamp))reasons.push("沿用")
      else if(Date.parse(s.sampled_at)!==Date.parse(stamp))reasons.push("时间不符")
      if(s.quality_code?.trim().toUpperCase()!=="GOOD")reasons.push("质量待核")
      items.push({id:u.unit_id+":"+s.id,unitId:u.unit_id,area:u.name,tag:s.source_tag||s.id,
        sensorId:s.id,name:s.name,metric:s.metric,value:s.value==null?"—":reading(s.value)+" "+s.unit,
        sample:s.sampled_at||"无采样时间",quality:s.quality_code||"未知",source:s.source_row==null?"无对应行":"原文件第 "+s.source_row+" 行",
        issue:reasons.length>0,reason:reasons.join(" · ")||"本帧有效"})
    }
  }
  return {kind:demo?"demo":"replay",site:demo?"示范仿真":replay!.site||"未分配",stamp,
    source:demo?"场景 "+frame.scenario_id:"回放批次 "+replay!.import_id+" · 第 "+(replay!.index+1)+" 帧",items}
}
export const topics={review:"哪里需要复核？",methane:"甲烷读数有哪些？",all:"查看全部依据"}
export type Topic=keyof typeof topics
export function summarize(brief:Brief,topic:Topic,term:string){
  const query=term.trim().toLowerCase()
  const scope=brief.items.filter(i=>[i.tag,i.area,i.name,i.metric,i.reason].join(" ").toLowerCase().includes(query))
  const alerts=scope.filter(i=>i.metric==="alarm")
  const points=scope.filter(i=>i.metric!=="alarm")
  const issues=points.filter(i=>i.issue)
  const gas=points.filter(i=>i.metric==="ch4_concentration")
  const water=points.filter(i=>i.metric==="methane")
  const items=topic==="methane"?[...gas,...water]:[...alerts,...issues,...(topic==="all"?points.filter(i=>!i.issue):[])]
  const counts=new Map<string,number>()
  for(const i of items)counts.set(i.reason,(counts.get(i.reason)||0)+1)
  const title=!scope.length?"没有匹配的依据":topic==="methane"?
    "气相 "+gas.length+" 个，水中 "+water.length+" 个":
    (brief.kind==="gateway"?"":alerts.length+" 条告警，")+points.length+" 个测点中 "+issues.length+" 个需复核"
  return {title,items,counts:[...counts],query}
}
