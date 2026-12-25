<script setup lang="ts">
import {computed,ref,onUnmounted,nextTick} from "vue"
import ShiftReport from "./ShiftReport.vue"
import BatchGas from "./BatchGas.vue"
import OutletSync,{type OutletAudit} from "./OutletSync.vue"
import LocalBrief from "../wanzi/LocalBrief.vue"
import {gatewayBrief} from "../wanzi/brief"
import VirtualPlantScene from "./VirtualPlantScene.vue"
import {useVirtualPlantStore} from "../../stores/virtualPlant"
import {api,identity} from "../../api"

type RecordValue={value:number|null;quality:string;reason:string}
type Point=RecordValue & {unit_id:string;review:boolean;change_limit:number|null;tag:string;area:string;metric:string;name:string;unit:string;source_unit:string;timestamp:string|null;max_age_s:number;age_s:number|null}
type History=RecordValue & {stamp:string;first_seen:string|null;delay_s:number|null}
type Timing={known:number;unknown:number;p95_s:number|null;maximum_s:number|null;late:number}
type Signoff={action:"ack"|"close";author:string;created:string;note:string}
type Incident={reviews?:Signoff[];id:number;tag:string;state:string;previous:string|null;checked:string;
  evidence:RecordValue & {timestamp:string|null;unit:string;change_limit:number|null;
  change?:{baseline:number;delta:number};samples:History[]}}
type Snapshot={mqtt?:{sequence:number;skipped:number;remaining:number};outlet?:OutletAudit;timing?:Timing;more?:boolean;events?:Incident[];change?:{status:string;delta:number;baseline:number;from:string;to:string}|null;status:string;site?:string;synthetic?:boolean;checked?:string;revision?:string;points:Point[];history:History[]}
const archiveBatch=ref<{import_id:string;site:string;original_filename:string;revision:string;source_classification:string}>()
const plant=useVirtualPlantStore()
const scene=ref<InstanceType<typeof VirtualPlantScene>>()
const detailOpen=ref(false)
const mode=ref<"list"|"map"|"events"|"brief">("list")
const pending=ref(false), cursors=ref<number[]>([])
function pageEvents(direction:number){
  const events=snapshot.value.events
  if(direction>0 && events?.length)cursors.value.push(events[events.length-1].id)
  else if(direction<0)cursors.value.pop()
  else cursors.value=[]
  selectedEvent.value=undefined
  snapshot.value.events=[]
  snapshot.value.more=false
  void refresh()
}
const selectedEvent=ref<number>()
const note=ref(""),feedback=ref(""),submitting=ref(false)
const canReview=computed(()=>identity.value?.role==="admin"||identity.value?.role==="operator")
const nextAction=computed(()=>incident.value?.reviews?.some(r=>r.action==="close")?null:
  incident.value?.reviews?.length?"close":"ack")
async function review(){
  const event=incident.value
  if(!event||!note.value.trim()||submitting.value||!nextAction.value)return
  submitting.value=true
  feedback.value=""
  try{
    await api.post("/virtual-plant/monitor/review",{event_id:event.id,revision:snapshot.value.revision,
      action:nextAction.value,note:note.value.trim()})
    if(selectedEvent.value===event.id){note.value="";feedback.value="处置记录已保存"}
  }catch(error:any){
    if(selectedEvent.value===event.id)feedback.value=error.response?.status===409?"进度或台账已变化，请核对后重试":"未确认写入，请刷新核对"
  }finally{submitting.value=false;void refresh()}
}
const dialog=ref<HTMLDialogElement>()
const snapshot=ref<Snapshot>({status:'starting',points:[],history:[]})
const tag=ref(''),filter=ref(''),issues=ref(false)
const brief=computed(()=>mode.value==="brief"?gatewayBrief(snapshot.value):null)
function inspectTag(id:string){
  const point=snapshot.value.points.find(p=>p.tag===id)
  if(point)select(point)
}
const active=computed(()=>snapshot.value.points.find(p=>p.tag===tag.value))
const needsReview=(p:Point)=>p.review||p.reason!=="good"
const mapPanel=ref<HTMLElement>()
const instrument=ref<HTMLElement>()
function jump(panel?:HTMLElement){
  panel?.scrollIntoView({block:"start"})
  panel?.focus({preventScroll:true})
}
const reviewPoints=computed(()=>snapshot.value.points.filter(needsReview))
const count=computed(()=>reviewPoints.value.length)
const position=computed(()=>reviewPoints.value.findIndex(p=>p.tag===tag.value))
async function visitIssue(step:number){
  const n=count.value
  if(!n)return
  const i=position.value<0?(step>0?0:n-1):(position.value+n+step)%n
  const target=reviewPoints.value[i]
  if(target.tag!==tag.value)select(target)
  await nextTick()
  scene.value?.focusUnit()
}
const incident=computed(()=>snapshot.value.events?.find(e=>e.id===selectedEvent.value))
const markedEvent=computed(()=>incident.value?.tag===tag.value?incident.value:undefined)
const markedSample=computed(()=>{
  const stamp=markedEvent.value?.evidence.timestamp
  return stamp?series.value.find(r=>r.stamp===stamp):undefined
})
const group=computed(()=>snapshot.value.points.filter(p=>p.unit_id===active.value?.unit_id))
function locate(id:string){
  const matches=snapshot.value.points.filter(p=>p.unit_id===id)
  const selected=matches.find(needsReview) || matches[0]
  if(selected)select(selected)
}
const overlay=computed(()=>{
  const markers:Record<string,{reading:string;issue:boolean}>={}
  for(const p of snapshot.value.points){
    if(markers[p.unit_id])continue
    const peers=snapshot.value.points.filter(q=>q.unit_id===p.unit_id)
    const problem=peers.filter(needsReview).length
    const reading=peers.length>1?peers.length+" 点 · "+problem+" 待核查":
      p.value===null?labels[p.reason]:num(p.value)+" "+p.unit
    markers[p.unit_id]={reading,issue:problem>0}
  }
  return {labels:markers,selected:active.value?.unit_id||""}
})
function showIncident(e:Incident){
  note.value="";feedback.value=""
  const p=snapshot.value.points.find(q=>q.tag===e.tag)
  if(p){select(p);selectedEvent.value=e.id}
}
function exportIncident(){
  const event=incident.value, point=active.value, data=snapshot.value
  if(!event||!point||point.tag!==event.tag)return
  const {tag,name,area,unit_id,source_unit,unit,metric,max_age_s}=point
  const record={schema:"gateway-event-v1",site:data.site,revision:data.revision,synthetic:data.synthetic,
    point:{tag,name,area,unit_id,source_unit,unit,metric,max_age_s},event}
  const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:"application/json"}))
  const link=document.createElement("a")
  link.href=url
  link.download="gateway-event-"+event.id+".json"
  link.click()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
const visible=computed(()=>snapshot.value.points.filter(p=>(!issues.value||needsReview(p)) &&
  [p.area,p.tag,p.name].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase())))
const labels:Record<string,string>={review:"甲烷变化",good:'有效',missing:'空值',absent:'本批缺报',stale:'过期',unit:'单位不符',quality:'质量异常',invalid:'数值异常',
  catchup:'正在补读历史快照，暂不显示实时读数。',starting:'正在读取网关状态',unauthorized:"当前账号配置未授权此网关厂站，请核对部署配置。",disabled:'未配置只读网关。请由部署人员设置 WATER_GATEWAY_DIR 并重启服务。',register:'测点台账不可用，请核对工艺单元、单位和位号。',offline:'无法读取快照或采集心跳超时。',format:'快照格式错误、位号重复、未登记或时间异常。',conflict:'时间回退或同一时刻读数冲突，本批未接收。',storage:'本机监测缓存不可用。',failed:'监测服务连接失败。'}
let timer:number|undefined, request:AbortController|undefined
function stop(){window.clearTimeout(timer);request?.abort()}
onUnmounted(stop)
async function refresh(){
  stop()
  if(!dialog.value?.open)return
  const controller=new AbortController()
  request=controller
  try{
    const {data}=await api.get<Snapshot>('/virtual-plant/monitor',{params:{tag:tag.value,pending:pending.value,before:cursors.value[cursors.value.length-1]},timeout:4500,signal:controller.signal})
    if(controller.signal.aborted)return
    if(snapshot.value.revision!==data.revision)selectedEvent.value=undefined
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
function open(){pending.value=false;cursors.value=[];mode.value="list";selectedEvent.value=undefined;dialog.value?.showModal();snapshot.value={status:'starting',points:[],history:[]};void refresh()}
function select(p:Point){selectedEvent.value=undefined;tag.value=p.tag;snapshot.value.history=[];snapshot.value.outlet=undefined;snapshot.value.timing=undefined;snapshot.value.change=null;void refresh()}
const time=(v?:string|null)=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'—'
const num=(v:number|null)=>v===null?'—':String(Number(v.toPrecision(6)))
const horizon=ref(300)
const timely=computed(()=>snapshot.value.history.filter(r=>r.delay_s!=null &&
  r.delay_s<horizon.value && r.delay_s<=(active.value?.max_age_s??0) && r.reason==='good').length)
function exportTiming(){
  const data=snapshot.value,point=active.value
  if(!data.timing||!point)return
  const record={schema:'gateway-timing-v1',site:data.site,revision:data.revision,synthetic:data.synthetic,
    checked:data.checked,tag:point.tag,max_age_s:point.max_age_s,horizon_s:horizon.value,
    timely:timely.value,summary:data.timing,
    samples:data.history.map(({stamp,first_seen,delay_s,reason})=>({stamp,first_seen,delay_s,reason}))}
  const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}))
  const link=document.createElement('a')
  link.href=url
  link.download='gateway-timing.json'
  link.click()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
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
  <dialog ref="dialog" :class="{wide:mode!=='list'}" aria-label="只读网关监测" class="gateway" @close="stop();detailOpen=false;mode='list';selectedEvent=undefined">
    <header><div><small>运行监测　/　只读</small><h2>{{snapshot.site||'网关状态'}}</h2></div>
      <b v-if="snapshot.status==='connected'">{{snapshot.synthetic?'合成联调数据':'网关记录 · 来源待现场核实'}}</b>
      <button @click="refresh">立即刷新</button><button @click="dialog?.close()">关闭监测</button>
    </header>
    <p v-if="snapshot.mqtt" role="status" class="mqtt-progress">
      MQTT · 已读至第 {{snapshot.mqtt.sequence}} 批
      <span v-if="snapshot.mqtt.remaining"> · 待补读 {{snapshot.mqtt.remaining}} 批</span>
      <strong v-if="snapshot.mqtt.skipped"> · 本地缓存累计漏读 {{snapshot.mqtt.skipped}} 批，请核查历史缺口</strong>
    </p>
    <section v-if="snapshot.status!=='connected'" role="status">
      <h3>{{labels[snapshot.status]||'网关不可用'}}</h3>
      <p>每 5 秒重试，异常期间不显示上次读数。示范仿真和历史回放保持独立。</p>
    </section>
    <template v-else>
      <div class="strip">采集检查　{{time(snapshot.checked)}}　 ·　每 5 秒刷新　 ·　{{snapshot.points.length}} 个测点
        <strong>需核查 {{count}}</strong>　台账 {{snapshot.revision?.slice(0,8)}}</div>
      <nav aria-label="网关视图">
        <button :aria-pressed="mode==='list'" @click="detailOpen=false;mode='list'">全部测点</button>
        <button :aria-pressed="mode==='map'" @click="detailOpen=false;mode='map'">三维定位</button>
        <button :aria-pressed="mode==='events'" @click="detailOpen=false;mode='events'">事件记录</button>
        <button :aria-pressed="mode==='brief'" @click="detailOpen=false;mode='brief'">烷仔复核</button>
      </nav>
      <button v-if="mode==='list' && detailOpen && active" class="back" @click="detailOpen=false">‹ 返回测点</button>
      <div class="columns" :class="{detail:detailOpen && active}">
        <section v-if="mode==='brief'">
          <LocalBrief v-if="brief" :key="snapshot.revision" :data="brief" :active="tag" @locate="inspectTag($event.tag)"/>
          <p v-else>缺少可复核的采集快照</p>
        </section>
        <section v-else-if="mode==='map'" class="map-panel" tabindex="-1" ref="mapPanel">
          <div class="toolbar">
            <span>示意布置 · 仅标注接入单元</span>
            <button v-if="active" class="map-jump" @click="jump(instrument)">查看趋势 ↓</button>
            <button @click="scene?.resetView()">全厂</button>
            <button @click="scene?.focusUnit()">聚焦所选</button>
          </div>
          <div v-if="count && active" class="rounds" data-testid="issue-rounds">
            <div aria-live="polite">
              <small>{{position<0?'待核查 '+count+' 点':'核查 '+(position+1)+' / '+count}} · {{active.area}}</small>
              <b>{{active.tag}} · {{labels[active.review?'review':active.reason]}}</b>
            </div>
            <button aria-label="上一个待核查测点" @click="visitIssue(-1)">‹</button>
            <button @click="visitIssue(1)">{{position<0?'开始核查':count===1?'定位':'下一点'}} ›</button>
          </div>
          <div class="gateway-map">
            <VirtualPlantScene v-if="plant.config" ref="scene" :gateway="overlay" @locate="locate"/>
            <p v-else>无法读取厂区布局，可切回全部测点查看读数。</p>
          </div>
          <p>橙色表示需核查。无标签的构筑物仅用于定位，不显示模拟液位、流向或设备运行状态。</p>
          <div class="group" v-if="active?.unit_id==='odor_system' && plant.config">
            <button @click="scene?.inspectGas()">集气设备近景</button>
            <button @click="scene?.inspectGas(true)">采样口特写</button>
          </div>
          <div class="group">
            <button v-for="p in group" :key="p.tag" :aria-pressed="p.tag===tag" @click="select(p);detailOpen=true">
              {{p.name}} · {{p.tag}}　{{needsReview(p)?labels[p.review?'review':p.reason]:num(p.value)+' '+p.unit}}
            </button>
          </div>
        </section>
        <section v-else-if="mode==='events'" class="journal">
          <div class="toolbar">
            <h3>状态变化</h3>
            <template v-if="identity">
              <label><input type="checkbox" v-model="pending" @change="pageEvents(0)"> 仅未办结</label>
              <button :disabled="!cursors.length" @click="pageEvents(-1)">上一页</button>
              <button :disabled="!snapshot.more" @click="pageEvents(1)">下一页</button>
            </template>
            <small v-else>最近 50 条</small>
          </div>
          <ShiftReport v-if="identity && snapshot.revision && snapshot.checked" :key="snapshot.revision" :revision="snapshot.revision" :checked="snapshot.checked" :labels="labels" />
          <p>按采集检查时间倒序排列。右侧显示所选位号当前状态。</p>
          <div class="event-list">
            <button v-for="e in snapshot.events" :key="e.id" :aria-pressed="e.id===selectedEvent" @click="showIncident(e)">
              <b>{{e.tag}} · {{e.state==='good'?'恢复有效':labels[e.state]}}</b>
              <span v-if="identity && e.state!=='good'">{{e.reviews?.length===2?'已办结':e.reviews?.length?'已签收':'待签收'}}</span>
              <small>{{time(e.checked)}}</small>
            </button>
            <p v-if="!snapshot.events?.length">本台账暂无事件</p>
          </div>
          <article v-if="incident" class="evidence">
            <b>历史记录 #{{incident.id}} · {{incident.tag}} · {{labels[incident.state]}}</b>
            <p>采样 {{time(incident.evidence.timestamp)}}　{{num(incident.evidence.value)}} {{incident.evidence.unit}}　{{incident.evidence.quality}}</p>
            <template v-if="incident.state==='review' && incident.evidence.change">
              <p>前五次中位数 {{num(incident.evidence.change.baseline)}} · 变化 {{num(incident.evidence.change.delta)}} {{incident.evidence.unit}} · 复核值 {{incident.evidence.change_limit}}</p>
              <div class="event-sample" v-for="r in incident.evidence.samples" :key="r.stamp">{{time(r.stamp)}}　{{num(r.value)}} {{incident.evidence.unit}}　{{r.quality}}</div>
            </template>
            <div v-for="r in incident.reviews" :key="r.action" class="review-entry">
              <b>{{r.action==='ack'?'签收':'办结'}} · {{r.author}}</b>　{{time(r.created)}}<br>{{r.note}}
            </div>
            <form v-if="canReview && nextAction && incident.state!=='good'" @submit.prevent="review">
              <label>处置备注<textarea v-model="note" required maxlength="500" rows="2" placeholder="填写核查情况或交接说明"></textarea></label>
              <button :disabled="submitting||!note.trim()">{{nextAction==='ack'?'签收事件':'办结事件'}}</button>
              <small> 仅登记人工复核，不改变仪表读数。</small>
            </form>
            <div role="status">{{feedback}}</div>
            <button @click="detailOpen=false;mode='map'">定位当前测点</button> <button @click="exportIncident">导出事件依据</button>
          </article>
        </section>
        <section v-else class="points">
          <div class="toolbar"><input v-model="filter" aria-label="搜索网关测点" placeholder="位号、区域、测点名"><label><input type="checkbox" v-model="issues"> 仅需核查</label></div>
          <div class="inventory">
            <button v-for="p in visible" :key="p.tag" :aria-pressed="tag===p.tag" @click="select(p);detailOpen=true">
              <span>{{p.name}}<small>{{p.area}} · {{p.tag}}</small></span>
              <span>{{num(p.value)}} {{p.unit}}<small :class="{warn:needsReview(p)}">{{labels[p.review?'review':p.reason]}} · {{p.age_s===null?'无时间':p.age_s+' 秒前'}}</small></span>
            </button>
            <p v-if="!visible.length">没有符合条件的测点</p>
          </div>
        </section>
        <section v-if="active" class="instrument" ref="instrument" tabindex="-1">
          <button v-if="mode==='map'" class="map-jump" @click="jump(mapPanel)">↑ 返回厂区</button>
          <small>{{active.area}}　/　{{active.tag}}　·　{{active.name}}</small>
          <h2>{{num(active.value)}} <small>{{active.unit}}</small></h2>
          <p>采样 {{time(active.timestamp)}}　·　{{labels[active.reason]}}　{{active.quality}}</p>
          <p>登记单位 {{active.source_unit}}　·　时效上限 {{active.max_age_s}} 秒</p>
          <aside v-if="active.change_limit" :class="{review:snapshot.change?.status==='review'}">
            <strong>甲烷变化核查 · {{snapshot.change?.status==='review'?'达到复核值':snapshot.change?.status==='within'?'未达到复核值':'暂不判断'}}</strong>
            <div v-if="snapshot.change?.baseline!=null">前五次中位数 {{num(snapshot.change.baseline)}}，本次变化 {{num(snapshot.change.delta)}} {{active.unit}}
              <br>{{time(snapshot.change.from)}} 至 {{time(snapshot.change.to)}}</div>
            <div v-else-if="snapshot.change?.status==='timing'">最近六条含首次读取超时或时间未知的记录，等待新的有效采样。</div>
            <div v-else>需要连续六条有效采样，超时或异常后重新积累。</div>
            <small>台账设定绝对变化 ≥ {{active.change_limit}} {{active.unit}} · 仅提示核查</small>
          </aside>
          <h3>近期采样　<small>本机缓存 · 最多 120 条</small></h3>
          <div class="event-pin" v-if="markedEvent && mode==='map'">
            <b>事件采样 · {{labels[markedEvent.state]}}</b>
            <span>{{time(markedEvent.evidence.timestamp)}} · {{num(markedEvent.evidence.value)}} {{markedEvent.evidence.unit}}</span>
            <small v-if="!markedEvent.evidence.timestamp">事件无采样时间</small>
            <small v-else-if="snapshot.history.length && !markedSample">当前趋势未包含该次采样</small>
            <button @click="mode='events'">返回事件</button>
          </div>
          <svg v-if="series.length" viewBox="0 0 580 160" aria-label="测点采样趋势">
            <g fill="#325066" font-size="12" v-if="range.length">
              <text v-if="range[0]!==range[1]" x="6" y="22">{{num(range[1])}}</text>
              <text x="6" :y="range[0]===range[1]?82:137">{{num(range[0])}}</text>
            </g>
            <path d="M86 18H568M86 76H568M86 133H568" stroke="#dce7eb" fill="none"/>
            <g v-if="mode==='map' && markedSample" aria-label="事件采样位置">
              <line :x1="markedSample.x" :x2="markedSample.x" y1="12" y2="147" stroke="#b74d13" stroke-dasharray="4 3"/>
              <rect :x="markedSample.x-7" :y="markedSample.y-7" width="14" height="14" rx="7" fill="none" stroke="#b74d13" stroke-width="2"/>
            </g>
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
        <section v-if="active" class="checks">
          <h3>采集与核对</h3>
          <OutletSync v-if="snapshot.outlet" :key="(snapshot.revision||'')+active.tag" :audit="snapshot.outlet"
            :site="snapshot.site" :checked="snapshot.checked" :synthetic="snapshot.synthetic" :revision="snapshot.revision"
            @select="inspectTag" @archived="archiveBatch=$event" />
          <details class="timing" v-if="snapshot.timing && snapshot.history.length" :key="active.tag">
            <summary>采集延迟　{{snapshot.timing.p95_s===null?'暂无已知时延':'P95 '+num(snapshot.timing.p95_s)+' 秒'}}　·　超时 {{snapshot.timing.late}} 条</summary>
            <div class="budget">
              <label>假设提前量
                <select v-model.number="horizon"><option v-for="n in [60,300,900,1800]" :key="n" :value="n">{{n/60}} 分钟</option></select>
              </label>
              <b>可及时使用 {{timely}} / {{snapshot.history.length}} 条</b>
            </div>
            <div class="delays" aria-label="按采样时间排列的首次读取延迟">
              <i v-for="r in snapshot.history" :key="r.stamp"
                :style="{height:r.delay_s==null?'100%':Math.max(6,100*r.delay_s/(snapshot.timing.maximum_s||1))+'%'}"
                :class="{unknown:r.delay_s==null,late:r.delay_s!=null && r.delay_s>active.max_age_s}"
                :title="time(r.stamp)+' · '+num(r.delay_s)+' 秒'"></i>
            </div>
            <p>最长 {{num(snapshot.timing.maximum_s)}} 秒　·　已知 {{snapshot.timing.known}} 条　·　未知 {{snapshot.timing.unknown}} 条</p>
            <p>从采样到本机首次读到，橙色超时，灰色未知。仅计质量合格、未超时且早于目标时刻的记录。未扣计算与通知用时。</p>
            <div class="arrivals"><table><thead><tr><th>采样</th><th>首次读取</th><th>秒</th></tr></thead>
            <tbody><tr v-for="r in snapshot.history.slice().reverse()" :key="r.stamp"><td>{{time(r.stamp)}}</td><td>{{time(r.first_seen)}}</td><td>{{num(r.delay_s)}}</td></tr></tbody></table></div>
            <button @click="exportTiming">导出时效依据</button>
          </details>
          <p v-if="!snapshot.outlet && !snapshot.history.length">等待采样记录</p>
        </section>
      </div>
    </template>
  </dialog>
  <BatchGas v-if="archiveBatch" :batch="archiveBatch" @close="archiveBatch=undefined"/>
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
.gateway.wide{width:min(1480px,97vw)}
.gateway nav{display:flex;gap:6px;margin:14px 16px 0}
.gateway nav button,.gateway .toolbar button,.gateway .group button{padding:7px 13px;font-size:13px}
.gateway button[aria-pressed=true]{background:#dff5f0;color:#085e55;border-color:#07857d}
.wide .columns{grid-template-columns:55% 45%}
.gateway-map{min-height:345px;height:44vh;position:relative;overflow:hidden;border-radius:10px;margin-top:12px}
.gateway-map :deep(.vp-unit-label){font-size:13px;background:#12374b;color:white;padding:6px 10px;border:1px solid white;box-shadow:0 3px 10px #102e4050}
.gateway-map :deep(.vp-unit-label.risk-attention){background:#923d0f}
.gateway-map :deep(.vp-unit-label.selected){outline:3px solid #16d9c0}
.gateway-map :deep(.vp-reading){display:block;color:white;font-size:12px}
.group{display:flex;gap:8px;flex-wrap:wrap}
.gateway .journal h3{margin-top:0}
.journal p,.map-panel p{color:#4e6974;font-size:13px}
.event-list{max-height:23vh;overflow:auto}
.event-list button{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:4px 0;width:100%;overflow-wrap:anywhere}
.evidence{margin-top:12px;background:#eef5f7;padding:14px;border-radius:10px;line-height:1.6;font-size:13px;overflow-wrap:anywhere}
.evidence button{margin-top:8px}
.evidence textarea{display:block;width:100%;border:1px solid #afc5d0;border-radius:6px;background:white;color:#183744;padding:8px;font:inherit}
.evidence form{padding:10px 0}
.review-entry{padding:8px 12px;margin:6px 0;background:#fff;border-left:3px solid #158478;white-space:pre-wrap}
.evidence form button{background:#0a7069;color:white}
.evidence form button:disabled{opacity:.6}
.gateway{border-radius:24px;background:#f5f4ef}
.gateway header{background:#232630;flex-wrap:wrap}
.gateway section{border-radius:19px}
.gateway button{border-radius:18px}
.inventory button{border:none;background:#f5f6f3;padding:14px}
.inventory button[aria-pressed=true]{background:#dceae3;box-shadow:none}
.gateway .timing{margin-top:12px;padding:13px 16px;border-radius:16px;background:#f5f4ef;font-size:13px}
.timing summary{cursor:pointer;font-weight:600}
.budget{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin:12px 0}
.budget select{background:white;border:none;padding:6px;border-radius:10px}
.delays{display:flex;gap:1px;align-items:end;height:48px}
.delays i{flex:1;max-width:32px;background:#328577;border-radius:4px 4px 0 0}
.delays .late{background:#b75322}
.delays .unknown{background:#adb1b5}
.arrivals{max-height:112px;overflow:auto;margin-bottom:10px}
.arrivals table{width:100%;text-align:left;font-size:12px}
.arrivals th{position:sticky;top:0;background:#f5f4ef}
.gateway .timing button{background:#242732;color:white}

.gateway[open]{position:fixed;inset:0;box-sizing:border-box;width:100%;height:100dvh;max-width:none;max-height:none;margin:0;display:flex;flex-direction:column;border-radius:0;overflow:hidden}
.gateway header{padding:12px 22px}
.gateway header h2{font-size:18px;overflow-wrap:anywhere}
.gateway header button,.gateway nav button{border:none}
.gateway nav button[aria-pressed=true]{background:#242732;color:white}
.gateway .columns{flex:1;min-height:0;gap:14px;padding:14px;grid-template-columns:minmax(306px,25%) minmax(0,1fr) minmax(350px,31%);overflow:auto}
.gateway .columns>section{margin:0;overflow:auto;overflow-wrap:anywhere}
.gateway .points{display:flex;flex-direction:column}
.gateway .inventory{max-height:none}
.gateway .checks h3{margin:3px 0 16px}
.gateway .instrument h2{font-size:38px}
.gateway .back{display:none}
.gateway.wide .columns{grid-template-columns:54% 1fr;grid-template-rows:minmax(0,1fr) auto}
.gateway.wide .columns>section:first-child{grid-row:span 2}
.gateway.wide .checks{max-height:32vh}
@media(min-width:801px) and (max-width:1110px){
 .gateway:not(.wide) .columns{grid-template-columns:310px 1fr;grid-template-rows:minmax(0,1fr) auto}
 .points{grid-row:span 2}
 .checks{max-height:32vh}
}
@media(max-width:800px){
 .gateway .columns,.gateway.wide .columns{display:block;padding:10px}
 .gateway .columns>section{padding:14px;margin-bottom:10px}
 .gateway.wide .checks{max-height:none}
 .gateway:not(.wide) .columns:not(.detail)>:not(.points),.gateway .detail .points{display:none}
 .gateway .back{display:block;align-self:flex-start;margin:8px 12px 0;border:0;padding:6px 12px}
 .gateway nav{margin:8px 10px 0;gap:4px}
 .gateway nav button{flex:1;padding:10px 0;font-size:12px}
 .toolbar{flex-wrap:wrap}
 .gateway .strip{font-size:12px;padding:9px 14px 0;line-height:1.7}
 .strip strong{margin:0 4px}
 .gateway header{padding:12px 14px;gap:6px}
 .gateway header div{width:100%}
 .gateway header small{display:none}
 .gateway header h2{font-size:16px}
 .gateway header button{font-size:12px;padding:9px}
 .gateway .arrivals table{min-width:420px}
}
.gateway .mqtt-progress{margin:8px 16px;font-size:13px;line-height:1.6}
.gateway .mqtt-progress strong{color:#ac490b}
.gateway .map-jump{display:none}
@media(max-width:800px){.gateway .map-jump{display:inline-flex}}
.rounds,.event-pin{display:flex;align-items:center;gap:7px;padding:10px 12px;margin-top:10px;border-radius:14px;overflow-wrap:anywhere}
.rounds{background:#113b42;color:white}
.rounds div{flex:1;min-width:0}
.rounds small,.rounds b{display:block;color:inherit;line-height:1.6}
.gateway .rounds div small{color:#c5eae1!important;opacity:1}
@media(max-width:800px){
 .gateway .map-panel .toolbar{display:flex;justify-content:flex-start;gap:6px}
 .gateway .map-panel .toolbar span{flex:0 0 100%}
 .gateway .map-panel .toolbar button{flex:1;padding:9px 4px;white-space:nowrap}
}
.rounds button{min-height:40px;min-width:40px;white-space:nowrap;border:none;border-radius:24px;color:#123d43;background:#d5f9ec}
.rounds button:first-of-type{font-size:20px;background:#27545c;color:white}
.event-pin{background:#fff1e2;color:#803606;flex-wrap:wrap;font-size:13px}
.event-pin button{margin-left:auto}
</style>
