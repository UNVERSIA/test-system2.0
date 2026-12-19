<script setup lang="ts">
import {computed,ref,onUnmounted} from "vue"
import {api} from "../../api"

type RecordValue={value:number|null;quality:string;reason:string}
type Point=RecordValue & {change_limit:number|null;tag:string;area:string;metric:string;name:string;unit:string;source_unit:string;timestamp:string|null;max_age_s:number;age_s:number|null}
type History=RecordValue & {stamp:string}
type Snapshot={change?:{status:string;delta:number;baseline:number;from:string;to:string}|null;status:string;site?:string;synthetic?:boolean;checked?:string;revision?:string;points:Point[];history:History[]}
const dialog=ref<HTMLDialogElement>()
const snapshot=ref<Snapshot>({status:'starting',points:[],history:[]})
const tag=ref(''),filter=ref(''),issues=ref(false)
const active=computed(()=>snapshot.value.points.find(p=>p.tag===tag.value))
const count=computed(()=>snapshot.value.points.filter(p=>p.reason!=='good').length)
const visible=computed(()=>snapshot.value.points.filter(p=>(!issues.value||p.reason!=='good') &&
  [p.area,p.tag,p.name].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase())))
const labels:Record<string,string>={good:'有效',missing:'空值',absent:'本批缺报',stale:'过期',unit:'单位不符',quality:'质量异常',invalid:'数值异常',
  starting:'正在读取网关状态',disabled:'未配置只读网关。请由部署人员设置 WATER_GATEWAY_DIR 并重启服务。',register:'测点台账不可用，请核对工艺单元、单位和位号。',offline:'无法读取快照或采集心跳超时。',format:'快照格式错误、位号重复、未登记或时间异常。',conflict:'时间回退或同一时刻读数冲突，本批未接收。',storage:'本机监测缓存不可用。',failed:'监测服务连接失败。'}
let timer:number|undefined, request:AbortController|undefined
function stop(){window.clearTimeout(timer);request?.abort()}
onUnmounted(stop)
async function refresh(){
  stop()
  if(!dialog.value?.open)return
  const controller=new AbortController()
  request=controller
  try{
    const {data}=await api.get<Snapshot>('/virtual-plant/monitor',{params:{tag:tag.value},timeout:4500,signal:controller.signal})
    if(controller.signal.aborted)return
    snapshot.value=data
    if(data.points.length&&!active.value){
      tag.value=data.points[0].tag
      return void refresh()
    }
  }catch{
    if(controller.signal.aborted)return
    snapshot.value={status:'failed',points:[],history:[]}
  }
  timer=window.setTimeout(refresh,5000)
}
function open(){dialog.value?.showModal();snapshot.value={status:'starting',points:[],history:[]};void refresh()}
function select(p:Point){tag.value=p.tag;snapshot.value.history=[];snapshot.value.change=null;void refresh()}
const time=(v?:string|null)=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'—'
const num=(v:number|null)=>v===null?'—':String(Number(v.toPrecision(6)))
const range=computed(()=>{
  const values=snapshot.value.history.flatMap(r=>r.value===null?[]:[r.value])
  return values.length?[Math.min(...values),Math.max(...values)]:[]
})
const series=computed(()=>{
  const h=snapshot.value.history
  if(!h.length)return []
  const first=Date.parse(h[0].stamp), duration=Math.max(1,Date.parse(h[h.length-1].stamp)-first)
  const [lo,hi]=range.value
  return h.map((r,i)=>({...r,x:86+482*(Date.parse(r.stamp)-first)/duration,
    y:r.value===null?145:hi===lo?78:133-115*(r.value-lo)/(hi-lo),
    link:i>0&&r.value!==null&&h[i-1].value!==null&&Date.parse(r.stamp)-Date.parse(h[i-1].stamp)<=(active.value?.max_age_s||0)*1000}))
})
</script>
<template>
  <button class="open-monitor" @click="open">只读网关监测 ↗</button>
  <dialog ref="dialog" aria-label="只读网关监测" class="gateway" @close="stop">
    <header><div><small>运行监测　/　只读</small><h2>{{snapshot.site||'网关状态'}}</h2></div>
      <b v-if="snapshot.status==='connected'">{{snapshot.synthetic?'合成联调数据':'网关记录 · 来源待现场核实'}}</b>
      <button @click="refresh">立即刷新</button><button @click="dialog?.close()">关闭监测</button>
    </header>
    <section v-if="snapshot.status!=='connected'" role="status">
      <h3>{{labels[snapshot.status]||'网关不可用'}}</h3>
      <p>每 5 秒重试，异常期间不显示上次读数。示范仿真和历史回放保持独立。</p>
    </section>
    <template v-else>
      <div class="strip">采集检查　{{time(snapshot.checked)}}　 ·　每 5 秒刷新　 ·　{{snapshot.points.length}} 个测点
        <strong>需核查 {{count}}</strong>　台账 {{snapshot.revision?.slice(0,8)}}</div>
      <div class="columns">
        <section>
          <div class="toolbar"><input v-model="filter" aria-label="搜索网关测点" placeholder="位号、区域、测点名"><label><input type="checkbox" v-model="issues"> 仅需核查</label></div>
          <div class="inventory">
            <button v-for="p in visible" :key="p.tag" :aria-pressed="tag===p.tag" @click="select(p)">
              <span>{{p.name}}<small>{{p.area}} · {{p.tag}}</small></span>
              <span>{{num(p.value)}} {{p.unit}}<small :class="{warn:p.reason!=='good'}">{{labels[p.reason]}} · {{p.age_s===null?'无时间':p.age_s+' 秒前'}}</small></span>
            </button>
            <p v-if="!visible.length">没有符合条件的测点</p>
          </div>
        </section>
        <section v-if="active" class="instrument">
          <small>{{active.area}}　/　{{active.tag}}　·　{{active.name}}</small>
          <h2>{{num(active.value)}} <small>{{active.unit}}</small></h2>
          <p>采样 {{time(active.timestamp)}}　·　{{labels[active.reason]}}　{{active.quality}}</p>
          <p>登记单位 {{active.source_unit}}　·　时效上限 {{active.max_age_s}} 秒</p>
          <aside v-if="active.change_limit" :class="{review:snapshot.change?.status==='review'}">
            <strong>甲烷变化核查 · {{snapshot.change?.status==='review'?'达到复核值':snapshot.change?.status==='within'?'未达到复核值':'暂不判断'}}</strong>
            <div v-if="snapshot.change?.baseline!=null">前五次中位数 {{num(snapshot.change.baseline)}}，本次变化 {{num(snapshot.change.delta)}} {{active.unit}}
              <br>{{time(snapshot.change.from)}} 至 {{time(snapshot.change.to)}}</div>
            <div v-else>需要连续六条有效采样，超时或异常后重新积累。</div>
            <small>台账设定绝对变化 ≥ {{active.change_limit}} {{active.unit}} · 仅提示核查</small>
          </aside>
          <h3>近期采样　<small>本机缓存 · 最多 120 条</small></h3>
          <svg v-if="series.length" viewBox="0 0 580 160" aria-label="测点采样趋势">
            <g fill="#325066" font-size="12" v-if="range.length">
              <text v-if="range[0]!==range[1]" x="6" y="22">{{num(range[1])}}</text>
              <text x="6" :y="range[0]===range[1]?82:137">{{num(range[0])}}</text>
            </g>
            <path d="M86 18H568M86 76H568M86 133H568" stroke="#dce7eb" fill="none"/>
            <g v-for="(r,i) in series" :key="r.stamp">
              <line v-if="r.link" :x1="series[i-1].x" :x2="r.x" :y1="series[i-1].y" :y2="r.y" stroke="#00897d" stroke-width="2"/>
              <circle :cx="r.x" :cy="r.y" r="3.5" :fill="r.value===null?'#b94728':'#00897d'"><title>{{time(r.stamp)}} · {{num(r.value)}} {{active.unit}} · {{labels[r.reason]}}</title></circle>
            </g>
          </svg>
          <div v-if="series.length" class="axis"><small>{{time(series[0].stamp)}}</small><small>{{time(series[series.length-1].stamp)}}</small></div>
          <p v-else>尚无历史采样</p>
          <p>红点为无效记录。超时断线，不补零。图形纵轴随窗口缩放，浓度不等于排放量。</p>
          <div class="recent"><div v-for="r in snapshot.history.slice(-12).reverse()" :key="r.stamp">{{time(r.stamp)}}　{{num(r.value)}} {{active.unit}}　{{r.quality}}　{{labels[r.reason]}}</div></div>
        </section>
      </div>
    </template>
  </dialog>
</template>
<style scoped>
.open-monitor,.gateway button{cursor:pointer;border:1px solid #b8cfd4;border-radius:8px;background:#fff;color:#18475b;padding:9px 13px;font:inherit}
.open-monitor{background:#086b69;color:white;font-size:14px;margin-bottom:12px}
.gateway{width:min(1140px,95vw);padding:0;border:0;border-radius:16px;background:#eef4f7;color:#203c4c;font-size:14px;font-variant-numeric:tabular-nums}
.gateway::backdrop{background:#102e4099}
.gateway header,.toolbar,.axis{display:flex;align-items:center;gap:12px;justify-content:space-between}
.gateway header{background:#12374b;padding:18px 24px;color:white}
.gateway header h2,.gateway header small{color:white!important;margin:4px 0}
.gateway header b{margin-right:auto;color:#9be7d7}
.strip{padding:14px 20px 0}
.strip strong{margin:0 22px;color:#984326}
.columns{display:grid;grid-template-columns:40% 1fr}
.gateway section{background:white;margin:14px;padding:18px;border-radius:12px;min-width:0}
.toolbar input[type=text],.toolbar input:not([type]){width:60%;border:1px solid #bbced5;border-radius:6px;padding:10px}
.inventory{margin-top:14px;max-height:54vh;overflow:auto}
.inventory button{display:flex;justify-content:space-between;align-items:center;text-align:left;width:100%;margin-bottom:7px;overflow-wrap:anywhere}
.inventory button span:last-child{text-align:right}
.inventory small{display:block;color:#4b6977;margin-top:5px}
.inventory small.warn{color:#a73917}
.inventory button[aria-pressed=true]{background:#e4f6f2;border-color:#07857d;box-shadow:inset 4px 0 #07857d}
.instrument{margin-left:0!important;overflow-wrap:anywhere}
.instrument h2{font-size:32px;margin:8px 0}
.instrument p,.axis,.recent{color:#4e6974;font-size:13px}
.instrument aside{padding:10px 14px;background:#ebf7f5;color:#164b48;font-size:13px;line-height:1.7;border-radius:8px}
.instrument aside.review{background:#fff1db;color:#893c10}
.instrument svg{width:100%;background:#f6fafb;border-radius:8px}
.recent{max-height:86px;overflow:auto;line-height:1.9}
</style>
