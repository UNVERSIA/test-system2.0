import {expect,test} from "vitest"
import {gatewayBrief,plantBrief,summarize,type GatewayPoint} from "../../src/components/wanzi/brief"
import type {PlantState} from "../../src/stores/virtualPlant"

const stamp="2026-01-01T10:00:00Z"
const p:GatewayPoint={tag:"G-1",area:"池",name:"甲烷",unit_id:"tank",value:0,unit:"%vol",metric:"ch4_concentration",
  quality:"GOOD",reason:"good",review:false,timestamp:stamp,max_age_s:60,age_s:1}

test("网关拒绝离线、缺少检查时间与冲突快照",()=>{
  for(const status of ["offline","conflict","failed","unauthorized"]){
    expect(gatewayBrief({status,checked:stamp,points:[p]})).toBeNull()
  }
  expect(gatewayBrief({status:"connected",points:[p]})).toBeNull()
})

test("真零与缺报分开，筛选后仅返回命中项",()=>{
  const b=gatewayBrief({status:"connected",checked:stamp,points:[p,{...p,tag:"G-2",value:null,reason:"absent"}]})!
  expect(summarize(b,"review","").items.map(e=>e.tag)).toEqual(["G-2"])
  expect(summarize(b,"methane","g-1").items[0].value).toBe("0 %vol")
  expect(summarize(b,"all","X").items).toHaveLength(0)
})

test("同一测点多项异常不重复计数，质量码可疑时不标为有效",()=>{
  const frame={data_mode:"UPLOADED",timestamp:stamp,alarms:[],replay:{import_id:"test",index:0},
    units:[{unit_id:"A",name:"池",sensors:[{id:"s",metric:"methane",source_tag:"D",sampled_at:"2026-01-01T09:59:00Z",quality_code:"BAD",value:null}]}]} as unknown as PlantState
  const answer=summarize(plantBrief(frame)!,"review","")
  expect(answer.items).toHaveLength(1)
  expect(answer.items[0].reason).toBe("缺测 · 沿用 · 质量待核")
  expect(plantBrief({...frame,data_mode:"LIVE"})).toBeNull()
})
