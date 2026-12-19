<script setup lang="ts">
import {computed,ref,watch,onMounted} from "vue"
import {api} from "../../api"
import {pendingPeriod,type Reference} from "./periodReference"

const fields={volume:"水量 m³",energy:"电耗 kWh",cost:"费用 元",cod:"COD",nh3:"氨氮",tn:"总氮",tp:"总磷"}
const objectives={methane:"甲烷 kg",energy:"电耗 kWh",cost:"费用 元"}
type Key=keyof typeof fields
type Values=Record<Key,number|""|null>&{source:string}
type Row=Values&{name:string;start:string;demo_kg?:number|""|null}
type Vector=Record<keyof typeof objectives,number>
type Ledger={sha256:string;boundary:string;count:number;flagged:number;start:string;end:string}
type Trace={lines:number[];peak_lines:Partial<Record<Key,number>>;sources:string[];values:Record<Key,number|null>}
type Result={ledger:Trace|null;name:string;kg:number|null;coverage:number|null;front:boolean;missing:string[];violations:string[];
  margins:Partial<Record<Key,number>>;dominated_by:string[];intensity:Vector|null;difference:Vector|null}
type Output={baseline_complete:boolean;feasible:number;scope:string;results:Result[];provenance:{ledger?:Ledger;label:string;site?:string}}
const reference=ref<Reference|undefined>(pendingPeriod.value)
pendingPeriod.value=undefined
const busy=ref(false),confirmed=ref(false),minutes=ref(60),error=ref("")
const result=ref<Output|null>(null),chosen=ref(0)
const selected=computed(()=>result.value?.results[chosen.value])
const limits=ref<Values>(blank())
const periods=ref<Row[]>([])
const frontier=computed(()=>result.value?.results.filter(r=>r.front)||[])
const showForm=ref(true)
const versions=ref<Ledger[]>([])
const ledger=ref("")
const ledgerError=ref("")
const current=computed(()=>versions.value.find(v=>v.sha256===ledger.value))
const cfg=reference.value?.parameters
const ledgerUrl=cfg?"/virtual-plant/ingestion/archive/"+cfg.import_id+"/ledgers?revision="+encodeURIComponent(cfg.revision):""
watch(ledger,()=>{confirmed.value=false;result.value=null;error.value=""},{flush:"sync"})
async function ledgers(event?:Event){
  if(!ledgerUrl||busy.value)return
  const input=event?.target as HTMLInputElement|undefined
  const file=input?.files?.[0]
  if(input)input.value=""
  busy.value=true
  ledgerError.value=""
  try{
    if(file){
      confirmed.value=false
      result.value=null
      if(file.size>4*1024*1024)throw new Error("文件超过 4 MiB")
      const form=new FormData()
      form.append("file",file)
      const {data}=await api.post<Ledger>(ledgerUrl,form)
      versions.value=[data,...versions.value.filter(v=>v.sha256!==data.sha256)]
      ledger.value=data.sha256
    }else versions.value=(await api.get<Ledger[]>(ledgerUrl)).data
  }catch(e:any){
    ledgerError.value=e.response?.data?.detail||e.message||"台账读取失败"
  }finally{busy.value=false}
}
function template(){
  const header="厂站,处理边界,台账来源,开始时间,结束时间,质量码,水量_m3,电耗_kWh,费用_元,出水COD峰值_mgL,出水氨氮峰值_mgL,出水总氮峰值_mgL,出水总磷峰值_mgL"
  const a=document.createElement("a")
  a.href=URL.createObjectURL(new Blob(["\ufeff"+header+"\r\n"],{type:"text/csv"}))
  a.download="period-ledger.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function blank():Values{
  return {source:"",volume:null,energy:null,cost:null,cod:null,nh3:null,tn:null,tp:null}
}
function add(){
  const prev=periods.value[periods.value.length-1]
  const stamp=prev?.start?Date.parse(prev.start+"Z")+minutes.value*60000:Date.parse(reference.value?.start||"2026-01-01T00:00:00Z")
  periods.value.push({...blank(),start:Number.isFinite(stamp)?new Date(stamp).toISOString().slice(0,19):"",
    name:prev?"工况 "+periods.value.length:"基准"})
}
function init(){
  if(reference.value){add();add();return}
  limits.value={volume:900,energy:520,cost:850,cod:38,nh3:3,tn:13,tp:.45,source:"教学假设，非许可限值"}
  const entries:[string,number,number,number,number,number|null][]=[
    ["基准",1.25,460,730,29,.32],["工况 A",.98,500,810,31,.35],["工况 B",1.08,415,710,32,.36],
    ["工况 C",.82,480,800,41,.32],["工况 D",.94,438,750,33,null]]
  for(const [name,demo_kg,energy,cost,cod,tp] of entries){
    add()
    Object.assign(periods.value[periods.value.length-1]!,{name,demo_kg,energy,cost,cod,tp,volume:1000,nh3:2,tn:11,source:"演示记录"})
  }
}
init()
watch([minutes,confirmed,limits,periods],()=>{result.value=null;error.value=""},{deep:true,flush:"sync"})
watch([minutes,()=>periods.value.map(p=>p.start).join(",")],()=>confirmed.value=false,{flush:"sync"})
const fmt=(n?:number|null)=>n==null?"—":Number(n.toPrecision(5)).toString()
const signed=(n:number)=>(n>0?"+":"")+fmt(n)
const max=(key:keyof Vector)=>Math.max(1e-10,...(result.value?.results.map(r=>r.intensity?.[key]||0)||[]))
function verdict(r:Result){
  if(r.missing.length)return "资料不足"
  if(r.violations.length)return "越界"
  if(!result.value?.baseline_complete)return "基准缺项"
  return r.front?"保留":"被支配"
}
// Restore input fields only. Never treat downloaded results as verified data.
async function restore(event:Event){
  const input=event.target as HTMLInputElement
  const file=input.files?.[0]
  input.value=""
  if(!file||busy.value)return
  busy.value=true
  result.value=null
  const invalid="文件格式不符，请选择本模块导出的比较 JSON。"
  try{
    if(file.size>16*1024*1024)throw new Error(invalid)
    const doc=JSON.parse(await file.text())
    const data=doc.inputs
    if(doc.method!=="period-pareto-v1"||!Array.isArray(data?.periods)||data.periods.length<2||
      data.periods.length>12||!Number.isInteger(data.minutes))throw new Error(invalid)
    const p=reference.value?.parameters
    const keys=["import_id","revision","unit_id","location","max_gap_seconds"] as const
    if(p?keys.some(k=>data.outlet?.[k]!==p[k]):data.outlet!==null)
      throw new Error("请先进入原批次的同一版本、出口和间隔，再载入工况。演示与归档不可混用。")
    const amount=(v:unknown)=>{
      if(v===null||typeof v==="number"&&Number.isFinite(v)&&v>=0&&v<=1e10)return v
      throw new Error(invalid)
    }
    function clean(v:Values){
      const out=blank()
      if(typeof v.source!=="string")throw new Error(invalid)
      out.source=v.source
      for(const k of Object.keys(fields) as Key[])out[k]=amount(v[k])
      return out
    }
    const next=data.periods.map((r:Row)=>{
      if(typeof r.name!=="string"||typeof r.start!=="string"||!Number.isFinite(Date.parse(r.start)))throw new Error(invalid)
      return {...clean(r),name:r.name,start:new Date(r.start).toISOString().slice(0,19),
        ...(p?{}:{demo_kg:amount(r.demo_kg)})}
    })
    const hash=data.ledger_sha256??""
    if(typeof hash!=="string"||hash!==(doc.provenance?.ledger?.sha256??"")||hash&&!versions.value.some(v=>v.sha256===hash))
      throw new Error("请先进入原批次并核实台账版本")
    if(hash&&next.some((r:Row)=>r.source||Object.keys(fields).some(k=>r[k as Key]!==null)))throw new Error(invalid)
    const checkedLimits=clean(data.limits)
    ledgerError.value=""
    ledger.value=hash
    limits.value=checkedLimits
    periods.value=next
    minutes.value=data.minutes
    confirmed.value=false
    error.value=""
  }catch(e){
    error.value=e instanceof Error&&e.message.startsWith("请先进入")?e.message:invalid
  }finally{busy.value=false}
}
async function run(){
  if(busy.value)return
  busy.value=true;error.value="";result.value=null
  const p=reference.value?.parameters
  const outlet=p?{unit_id:p.unit_id,location:p.location,import_id:p.import_id,revision:p.revision,max_gap_seconds:p.max_gap_seconds}:null
  const body={outlet,ledger_sha256:ledger.value||null,minutes:minutes.value,confirmed:confirmed.value,limits:limits.value,
    periods:periods.value.map(r=>({...(ledger.value?{name:r.name}:r),start:r.start+"Z"}))}
  try{
    const {data}=await api.post<Output>("/virtual-plant/ingestion/archive/compare-periods",
      JSON.parse(JSON.stringify(body,(key,v)=>v===""&&key!=="source"&&key!=="name"?null:v)))
    result.value=data
    const check=data.results.findIndex(r=>r.missing.length||r.violations.length)
    chosen.value=check<0?0:check
    showForm.value=false
  }catch(e:any){
    showForm.value=true
    const message=e.response?.data?.detail
    error.value=typeof message==="string"?message:"比较失败，请核对工况名称、时段、数值及服务连接。"
  }finally{busy.value=false}
}
onMounted(()=>{if(!reference.value)void run();else void ledgers()})
function download(){
  const a=document.createElement("a")
  a.href=URL.createObjectURL(new Blob([JSON.stringify(result.value,null,2)],{type:"application/json"}))
  a.download="period-comparison.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<section class="periods full-width" data-testid="period-study">
  <header>
    <div><small>多目标比较　/　{{reference?(reference.source_classification==='DEIDENTIFIED_DEMO'?'归档合成样例':'归档 · 未核实上传'):'合成演示'}}</small>
    <h3>哪些工况同时满足水质与预算？</h3></div>
    <button @click="showForm=!showForm" :disabled="busy">{{showForm?'收起输入':'编辑约束与工况'}}</button>
    <button v-if="result" @click="download">导出比较依据</button>
  </header>
  <p v-if="reference">{{reference.site}} · {{reference.parameters.unit_id}} / {{reference.parameters.location}}　批次 {{reference.parameters.import_id}}　最大间隔 {{reference.parameters.max_gap_seconds}} 秒</p>
  <p v-else>独立演示，所有数值均为假设。使用本厂记录时，请从甲烷排放预测 → 选择历史批次 → 甲烷核算与回测 → 比较历史工况进入。</p>
  <form v-show="showForm" @submit.prevent="run">
    <fieldset :disabled="busy">
      <div class="tools"><label>每段时长（分钟） <input type="number" min="1" max="44640" v-model.number="minutes" required></label>
        <label>载入原比较输入 <input type="file" accept=".json" @change="restore"></label>
        <button type="button" :disabled="periods.length>=12" @click="add">添加工况</button>
        <button type="button" :disabled="periods.length<=2" @click="periods.pop()">移除末行</button>
      </div>
      <div v-if="reference" class="ledger">
        <label>工况来源 <select v-model="ledger" aria-label="选择运行台账">
          <option value="">手工录入</option>
          <option v-for="v in versions" :key="v.sha256" :value="v.sha256">{{v.boundary}} · {{v.count}} 段 · {{v.sha256.slice(0,12)}}</option>
        </select></label>
        <button type="button" @click="ledgers()">刷新版本</button>
        <details>
          <summary>添加运行台账 CSV</summary>
          <p>文件将随本批次保存。每行填一个时段的增量和出水峰值，不能填累计表底或瞬时流量。时间示例 2026-01-01T00:00:00+08:00，质量码 GOOD、BAD 或 UNCERTAIN。只接受 UTF-8，最大 4 MiB。</p>
          <button type="button" @click="template">下载空模板</button>
          <label>保存并关联 <input aria-label="上传运行台账" type="file" accept=".csv" @change="ledgers"></label>
        </details>
        <p v-if="ledgerError" role="alert">{{ledgerError}}</p>
        <p v-if="current">{{current.start}} 至 {{current.end}}　·　异常或缺项 {{current.flagged}} 段　·　仅使用台账数据，手填值暂不参与。</p>
      </div>
      <p>第一行为约束，水量填下限，其余填上限。各工况填同一时段总水量、总电耗、总运行费与出水峰值（mg/L）。缺项留空，首个工况为基准。时间均为 UTC。</p>
      <div class="inputs">
        <table><thead><tr><th>名称</th><th>开始时间 UTC</th><th v-if="!reference">甲烷 kg</th>
          <th v-for="(label,k) in fields" :key="k">{{label}}</th><th>依据 / 来源</th></tr></thead>
          <tbody>
            <tr><td>约束</td><td>各时段共用</td><td v-if="!reference">—</td>
              <td v-for="(label,k) in fields" :key="k"><input :aria-label="'约束 '+label" v-model.number="limits[k]" type="number" min="0" step="any"></td>
              <td><input class="txt" v-model="limits.source" aria-label="约束来源" maxlength="120"></td></tr>
            <tr v-for="(r,i) in periods" :key="i">
              <td><input :aria-label="'工况名称 '+i" v-model.trim="r.name" maxlength="120" required></td>
              <td><input class="stamp" type="datetime-local" step="1" :aria-label="'时段 '+i" v-model="r.start" required></td>
              <td v-if="!reference"><input type="number" min="0" step="any" :aria-label="r.name+' 甲烷'" v-model.number="r.demo_kg"></td>
              <td v-if="ledger" colspan="8">按起止时间匹配台账，比较后查看取数依据</td>
              <template v-else>
              <td v-for="(label,k) in fields" :key="k"><input :aria-label="r.name+' '+label" v-model.number="r[k]" type="number" min="0" step="any"></td>
              <td><input class="txt" :aria-label="r.name+' 来源'" v-model="r.source" maxlength="120"></td></template>
            </tr>
          </tbody>
        </table>
      </div>
      <label v-if="reference" class="check"><input type="checkbox" v-model="confirmed" required>已逐段核对干基、工况气量、绝压、同一出口及处理负荷可比性</label>
      <button class="primary" type="submit">{{busy?'核查中…':'重新比较'}}</button>
    </fieldset>
  </form>
  <p v-if="error" role="alert">{{error}}</p>
  <template v-if="result">
    <div class="summary">
      <b v-if="!result.baseline_complete">暂无法比较</b>
      <b v-else>{{result.feasible}} / {{periods.length}} 个工况满足约束</b>
      <span>{{!result.baseline_complete?'基准资料不完整，暂停排序':!frontier.length?'无可行工况，请检查排除原因':'保留 '+frontier.map(r=>r.name).join('、')}}</span>
    </div>
    <p>每千立方米处理水量的强度，三项均越低越好。若另一可行工况三项均不高、至少一项更低，则当前工况被支配。点击行查看约束余量。</p>
    <div class="rows">
      <div class="line heading"><b>时段</b><b v-for="(label,k) in objectives" :key="k">{{label}}</b><b>筛选结果</b></div>
      <button v-for="(r,i) in result.results" :key="r.name" class="line" :aria-pressed="chosen===i" @click="chosen=i">
        <strong>{{r.name}}</strong>
        <span v-for="(_,k) in objectives" :key="k" class="measure">
          <i><i :style="{width:(r.intensity?100*r.intensity[k]/max(k):0)+'%'}"></i></i>{{fmt(r.intensity?.[k])}}
        </span>
        <em :class="{retained:r.front,issue:r.missing.length||r.violations.length}">{{verdict(r)}}</em>
      </button>
    </div>
    <div v-if="selected" class="why">
      <b>{{selected.name}}　{{[...selected.missing,...selected.violations].join(' · ')||(selected.dominated_by.length?'被 '+selected.dominated_by.join('、')+' 支配':verdict(selected))}}</b>
      <p>{{periods[chosen].start}} UTC　·　甲烷量 {{fmt(selected.kg)}} kg　{{selected.coverage==null?'':'· 覆盖 '+fmt(selected.coverage*100)+'%'}}</p>
      <details v-if="selected.ledger && result.provenance.ledger" class="ledger">
        <summary>台账取数依据 · {{result.provenance.ledger.boundary}} · {{selected.ledger.lines.length}} 段</summary>
        <p>{{selected.ledger.sources.join('、')}}　·　CSV 行 {{selected.ledger.lines.join('、')||'无匹配'}}　·　SHA-256 {{result.provenance.ledger.sha256}}</p>
        <div class="margins"><div v-for="(label,k) in fields" :key="k">{{label}}<b>{{fmt(selected.ledger.values[k])}}</b><small v-if="selected.ledger.peak_lines[k]">峰值行 {{selected.ledger.peak_lines[k]}}</small></div></div>
      </details>
      <p v-if="selected.difference">相对基准的强度差　<span v-for="(label,k) in objectives" :key="k">{{label}}　{{signed(selected.difference[k])}}　　 </span></p>
      <p>约束余量为限值减读数，水量为读数减下限。水质单位 mg/L，负数表示越界。</p>
      <div class="margins"><div v-for="(label,k) in fields" :key="k">{{label}} 余量<b :class="{issue:(selected.margins[k]??0)<0}">{{fmt(selected.margins[k])}}</b></div></div>
    </div>
    <p>{{result.scope}}</p>
  </template>
</section>
</template>
<style scoped src="./periodStudy.css"></style>
