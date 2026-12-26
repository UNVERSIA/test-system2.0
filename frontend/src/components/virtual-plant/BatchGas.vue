<script setup lang="ts">
import { nextTick, computed, onMounted, ref, watch } from "vue";
import {stagePeriod} from "./periodReference"
import { api } from "../../api";

type Outlet = {unit_id:string;location:string;count:number};
import {fmt,names,type Report} from "./outletReport"
import ForecastTrace from "./ForecastTrace.vue"
import ReportSheet from "./ReportSheet.vue"
import OutletOutlook from "./OutletOutlook.vue"
import outlookCss from "./outlook.css?raw"
import RollingReport from "./RollingReport.vue"
import rollingCss from "./rolling.css?raw"
import css from "./report.css?raw"
const sheet=ref<InstanceType<typeof ReportSheet>>()
const preview=ref<HTMLDialogElement>()
const frame=ref<HTMLIFrameElement>()
const tab=ref('overview')
const settings=ref(true)
const html=ref("")
function prepare(){
  if(!sheet.value)return
  const doc=document.implementation.createHTMLDocument("寻清问碳 · 单出口甲烷核算")
  doc.documentElement.lang="zh-CN"
  const charset=doc.createElement('meta')
  charset.setAttribute('charset','utf-8')
  doc.head.prepend(charset)
  const policy=doc.createElement("meta")
  policy.httpEquiv="Content-Security-Policy"
  policy.content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
  doc.head.append(policy)
  const style=doc.createElement("style")
  style.textContent=css+"\n"+rollingCss+"\n"+outlookCss
  doc.head.append(style)
  doc.body.append(sheet.value.$el.cloneNode(true))
  html.value="<!doctype html>"+doc.documentElement.outerHTML
  preview.value?.showModal()
}
function saveSheet(){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([html.value],{type:"text/html;charset=utf-8"}))
  a.download="CH4-"+props.batch.import_id.slice(0,8)+".html"
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
const props = defineProps<{batch:{import_id:string;original_filename:string;revision:string|null;site:string;source_classification:string}}>();
const emit = defineEmits<{close:[]}>();
const host = ref<HTMLDialogElement>();
const base = "/virtual-plant/ingestion/archive";
const outlets = ref<Outlet[]>([]);
const selected = ref(0);
const outlet = computed(()=>outlets.value[selected.value]);
const gap = ref(300), cadence = ref(300);
const start = ref(""), end = ref("");
const confirmed = ref(false), test = ref(false), busy = ref(false), error = ref("");
const report = ref<Report|null>(null);
const page = ref(0);
const focusTime=ref('')
const gapsOnly = ref(false);
async function locateSample(index:number){
  const sample=report.value?.samples[index]
  if(!sample)return
  gapsOnly.value=false
  tab.value='rows'
  await nextTick()
  page.value=Math.floor(index/25)
  focusTime.value=sample.timestamp
  await nextTick()
  host.value?.querySelector<HTMLElement>('tr.spotlight')?.focus()
}
const rows = computed(()=> report.value?.samples.filter(r=>!gapsOnly.value || r.excluded || r.issues.length) || []);
const visibleRows = computed(()=>rows.value.slice(page.value*25,page.value*25+25));
const time = (t:string)=>new Date(t).toLocaleString("zh-CN",{hour12:false});

const duration = (s:number)=>Number((s/60).toFixed(3)) + " 分钟";
const peakRate = computed(()=>report.value?.samples.reduce((m,r)=>Math.max(m,r.kg_ch4_h??0),0) || 0);
const marks = computed(()=>{
  const r=report.value;
  if (!r || !r.duration_seconds) return [];
  const scale=900/(r.duration_seconds*1000);
  const origin=Date.parse(r.start);
  const peak=peakRate.value||1;
  const y=(v:number|null)=>v==null ? 106 : 106-92*v/peak;
  return r.samples.slice(1).map((row,i)=>({
    x1:(Date.parse(r.samples[i].timestamp)-origin)*scale, x2:(Date.parse(row.timestamp)-origin)*scale,
    y1:y(r.samples[i].kg_ch4_h),y2:y(row.kg_ch4_h), included:row.included, rate:row.kg_ch4_h,
    title:time(row.timestamp)+" · "+(row.excluded||fmt(row.kg_ch4_h)+" kg CH₄/h")
  }));
});
watch([selected,gap,cadence,start,end,confirmed,test],()=>{report.value=null;error.value="";page.value=0;});
watch([selected,start,end],()=>confirmed.value=false);
watch(confirmed,v=>{if(!v)test.value=false;});
watch(gapsOnly,()=>page.value=0);
onMounted(async()=>{
  host.value?.showModal();
  busy.value=true;
  try{
    const {data}=await api.get(base+"/"+props.batch.import_id+"/gas-outlets",{params:{revision:props.batch.revision}});
    outlets.value=data.outlets;
    if(!outlets.value.length) error.value="此批次没有气相甲烷浓度，请核对导入字段。";
  }catch(e:any){ error.value=e.response?.data?.detail||"批次读取失败"; }
  finally{busy.value=false;}
});
async function run(){
  busy.value=true; focusTime.value=''; report.value=null;error.value="";page.value=0;gapsOnly.value=false;
  try{
    const {data}=await api.post<Report>(base+"/gas-report",{
      import_id:props.batch.import_id,revision:props.batch.revision,unit_id:outlet.value.unit_id,
      location:outlet.value.location,max_gap_seconds:gap.value,cadence_seconds:cadence.value,
      confirmed_dry_absolute:confirmed.value,backtest:test.value,
      start:start.value?new Date(start.value).toISOString():null,end:end.value?new Date(end.value).toISOString():null
    });
    report.value=data;tab.value='overview';settings.value=!confirmed.value;
    host.value?.scrollTo(0,0)
  }catch(e:any){const detail=e.response?.data?.detail; error.value=typeof detail==="string"?detail:"检查时间范围和间隔后重试";}
  finally{busy.value=false;}
}
function download(){
  const link=document.createElement("a");
  const url=URL.createObjectURL(new Blob([JSON.stringify(report.value,null,2)],{type:"application/json"}));
  link.href=url; link.download="CH4-"+props.batch.import_id.slice(0,8)+".json"; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
</script>

<template>
  <Teleport to="body">
    <dialog class="gas-desk" ref="host" aria-label="批次甲烷核算" @close="emit('close')">
      <header>
        <div><small>{{ batch.site }} · {{ batch.original_filename }} · {{ batch.source_classification==='DEIDENTIFIED_DEMO'?'合成样例':'未核实上传' }}</small>
          <h2>单出口甲烷核算与回测</h2></div>
        <div class="controls">
          <button v-if="report" :aria-expanded="settings" @click="settings=!settings">{{settings?'收起设置':'核算设置'}}</button>
          <button @click="host?.close()">关闭</button>
        </div>
      </header>
      <form v-if="outlet" v-show="settings || !report" @submit.prevent="run">
        <fieldset :disabled="busy">
          <div class="fields">
            <label>工艺单元 / 出口<select v-model="selected"><option v-for="(o,i) in outlets" :key="i" :value="i">{{ o.unit_id }} / {{ o.location || '未绑定' }} · {{ o.count }} 条</option></select></label>
            <label>起始时间<input v-model="start" type="datetime-local" step="1"/></label>
            <label>结束时间<input v-model="end" type="datetime-local" step="1"/></label>
            <label>最大间隔（秒）<input v-model.number="gap" type="number" min="1" max="86400" required /></label>
          </div>
          <small>按本机时区填写，留空取批次首尾。仅累加相邻合格读数间的时段，最大间隔需按采样计划设定。</small>
          <p v-if="!outlet.location">请在长表的测点位置列填写出口编号并重新导入。</p>
          <label class="check"><input type="checkbox" v-model="confirmed"/>已核实本时段为同一密闭出口、干基浓度、干气工况流量与绝压，适用理想气体近似</label>
          <div class="controls">
            <label class="check"><input type="checkbox" v-model="test" :disabled="!confirmed"/>比较 AI 与统计基线</label>
            <label v-if="test">预测步长（秒） <input v-model.number="cadence" type="number" min="1" :max="gap" required /></label>
            <button class="primary" :disabled="!outlet.location">{{ confirmed?'计算覆盖时段总量':'仅检查覆盖率' }}</button>
          </div>
        </fieldset>
      </form>
      <p v-if="busy" role="status">正在核对批次与采样记录…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <section v-if="report" data-testid="gas-result">
        <div class="controls toolbar">
          <nav aria-label="核算视图">
            <button :aria-pressed="tab==='overview'" @click="tab='overview'">{{confirmed?'出口核算摘要':'覆盖率检查'}}</button>
            <button v-if="report.evaluation || report.outlook" :aria-pressed="tab==='forecast'" @click="tab='forecast'">预测复核</button>
            <button :aria-pressed="tab==='rows'" @click="tab='rows'">采样明细</button>
          </nav>
          <button v-if="confirmed" @click="stagePeriod(report);$router.push('/optimization')">比较历史工况</button>
          <button class="primary" @click="prepare">预览与打印报告</button></div>
        <div hidden><ReportSheet ref="sheet" :r="report" :filename="batch.original_filename"/></div>
        <dialog class="print-dialog" ref="preview" aria-label="甲烷报告预览">
          <header><b>核算报告 · A4</b><button @click="saveSheet">下载离线 HTML</button>
          <button class="primary" @click="frame?.contentWindow?.print()">打印 / 保存 PDF</button>
          <button @click="preview?.close()">返回核算</button></header>
          <iframe ref="frame" title="核算报告内页" :srcdoc="html"></iframe>
        </dialog>
        <div v-show="tab==='overview'" class="overview">
        <div class="cards">
          <div>有效时段估算 · kg CH₄<b>{{ report.covered_kg_ch4===null?(confirmed?'无法估算':'未确认口径'):fmt(report.covered_kg_ch4) }}</b></div>
          <div class="coverage">时间覆盖率<i v-if="report.coverage!==null" :style="{'--filled':report.coverage*360+'deg'}"></i><b>{{ report.coverage===null?'无时间跨度':(report.coverage*100).toFixed(1)+'%' }}</b></div>
          <div>有效时长 / 总时长<b>{{ duration(report.covered_seconds) }} / {{ duration(report.duration_seconds) }}</b></div>
          <div>合格时刻 / 采样时刻<b>{{ report.valid_points }} / {{ report.samples.length }}</b></div>
        </div>
        <p>{{ report.scope }}。批次质量 {{ report.grade }}，隔离 {{ report.quarantined_rows }} 行。</p>

        <div v-if="marks.length" class="plot">
          <strong>{{ confirmed?'甲烷流率 · kg CH₄/h':'候选时段' }}</strong>　<span>绿色为有效时段，浅橙色为未覆盖时段。点击区间查看源行</span>
          <small v-if="confirmed && report.covered_kg_ch4!==null"> · 流率范围 0 至 {{ fmt(peakRate) }} kg/h</small>
          <svg viewBox="0 0 900 127" role="img" aria-label="实际时间覆盖与甲烷流率">
            <rect width="900" height="123" fill="#fce7d4"/>
            <g v-for="(m,i) in marks" :key="i" @click="locateSample(i+1)">
              <rect :x="m.x1" :width="m.x2-m.x1" height="123" fill="transparent" class="hit"/>
              <title>{{ m.title }}</title>
              <rect shape-rendering="crispEdges" v-if="m.included" :x="m.x1" :width="m.x2-m.x1" height="123" fill="#e1f4f0"/>
              <line v-if="m.included && m.rate!==null" :x1="m.x1" :y1="m.y1" :x2="m.x2" :y2="m.y2" stroke="#006f68" stroke-width="2"/>
            </g>
          </svg>
          <div class="dates"><span>{{ time(report.start) }}</span><span>{{ time(report.end) }}</span></div>
        </div>
        <p v-if="report.coverage!==1" class="warning">未覆盖时段不补零、不外推。<span v-for="(s,k) in report.excluded_seconds" :key="k">{{ k }} {{ duration(s) }}　</span></p>
        <section v-if="report.change" class="changes">
          <h3>相邻有效时刻最大流率变化　{{fmt(report.change.delta)}} kg CH₄/h</h3>
          <small>{{time(report.change.start)}} 至 {{time(report.change.end)}} · 四项贡献合计为流率变化，仅解释公式。</small>
          <div class="driver-grid">
            <div v-for="d in report.change.drivers" :key="d.metric">{{d.name}}
              <b :class="{up:d.contribution>0}">{{d.contribution>0?'+':''}}{{fmt(d.contribution)}}</b>
              <small>{{fmt(d.before)}} → {{fmt(d.after)}} {{d.unit}}</small>
            </div>
          </div>
        </section>
        </div>
        <OutletOutlook v-if="report.outlook" v-show="tab==='forecast'" :data="report.outlook"/>
        <div v-show="tab==='forecast'">
          <ForecastTrace v-if="report.evaluation?.status==='evaluated'" :data="report.evaluation"
            @locate="stamp=>locateSample(report?.samples.findIndex(r=>r.timestamp===stamp)??-1)" />
        <section v-if="report.evaluation" class="model">
          <h3>单步回测 · {{ report.evaluation.windows }} 个窗口</h3>
          <p v-if="report.evaluation.timing" data-testid="timing-audit">
            按网关首读时间剔除 {{ report.evaluation.timing.expired }} 个输入迟到窗口、{{ report.evaluation.timing.unavailable_labels }} 个训练结果迟到窗口。
            <template v-if="report.evaluation.timing.blocks[1].min_lead_s != null">测试输入最短提前 {{ fmt(report.evaluation.timing.blocks[1].min_lead_s) }} 秒到齐。</template>
          </p>
          <p v-else-if="report.evaluation.status==='evaluated'" data-testid="timing-audit">仅按采样时间回测，无法验证数据当时是否已经到齐。</p>
          <p v-if="report.evaluation.reason">{{ report.evaluation.reason }}</p>
          <template v-else>
            <small>按时间先后训练 {{ report.evaluation.train_count }} 个，测试 {{ report.evaluation.test_count }} 个。测试从 {{ time(report.evaluation.test_start) }} 开始。</small>
            <table><thead><tr><th>方法</th><th>平均绝对误差</th><th>均方根误差</th><th>平均偏差</th><th>高值漏报</th><th>误报</th></tr></thead>
              <tbody><tr v-for="(m,key) in report.evaluation.metrics" :key="key">
                <td>{{ names[key] }}</td><td>{{ fmt(m.mae) }}</td><td>{{ fmt(m.rmse) }}</td><td>{{ fmt(m.bias) }}</td>
                <td>{{report.evaluation.high_values.counts[key].missed}}</td>
                <td>{{report.evaluation.high_values.counts[key].false_positives}}</td>
              </tr></tbody>
            </table>
            <p>高值按超过训练段第 90 百分位 {{fmt(report.evaluation.high_values.threshold)}} kg CH₄/h 统计。测试段有 {{ report.evaluation.high_values.actual_count }} 个高值时刻，不能用作安全阈值。</p>
            <p>本段随机森林的平均绝对误差{{ report.evaluation.better_than_both?'低于两种基线':'未同时低于两种基线' }}。相对变化森林{{ report.evaluation.relative_better?'低于两种基线':'未同时低于两种基线' }}。目标是公式估算流率，单位 kg CH₄/h。不能据此判定现场精度。</p>
          </template>
        </section>
        <section class="model" v-if="report.evaluation?.rolling">
          <h3>滚动验证与误差区间</h3>
          <RollingReport v-if="report.evaluation.rolling.status==='evaluated'" :r="report.evaluation.rolling" :cadence="report.evaluation.cadence_seconds"/>
          <p v-else>{{report.evaluation.rolling.reason}}</p>
        </section>
        </div>
        <div v-show="tab==='rows'" class="records">
        <div class="controls"><h3>逐时刻明细</h3><label class="check"><input v-model="gapsOnly" type="checkbox"/>只看异常与断档</label><button @click="download">导出核算与回测 JSON</button></div>
        <small>区间累计量归到右端时刻。导出含批次标识、原始读数及源行，请在本地保管。</small>
        <div class="scroll"><table><thead><tr><th>时刻</th><th>流率 kg/h</th><th>区间 kg</th><th>源行</th><th>未计入原因</th></tr></thead>
          <tbody><tr v-for="r in visibleRows" :key="r.timestamp" tabindex="-1" :class="{spotlight:focusTime===r.timestamp}"><td>{{ time(r.timestamp) }}</td><td>{{ fmt(r.kg_ch4_h) }}</td><td>{{ fmt(r.interval_kg) }}</td><td>{{ r.sources.map(s=>s.row).join(', ') }}</td><td>{{ r.issues.join('、') || r.excluded || (r.seconds ? '—':'首个时刻') }}</td></tr></tbody>
        </table></div>
        <footer><small>{{ report.formula }} · 共 {{ rows.length }} 条</small><button :disabled="page===0" @click="page--">上一页</button><button :disabled="(page+1)*25>=rows.length" @click="page++">下一页</button></footer>
        </div>
      </section>
    </dialog>
  </Teleport>
</template>
<style scoped>
dialog{margin:auto;max-height:91vh;overflow:auto;width:min(1040px,96vw);padding:20px 24px;border:1px solid #c5dcde;border-radius:16px;background:white;color:#193e4e;font-size:14px;line-height:1.5}
dialog::backdrop{background:#09293380}
header,.controls,.dates,footer{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
h2,h3,p{margin:5px 0 9px}
small,.dates,.plot span{font-size:12px;color:#496777}
button,select,input{font:inherit;color:#173b49;border-radius:6px;background:white;border:1px solid #b5cdd2;padding:7px;min-width:0}
button{cursor:pointer;padding:7px 12px}
button:disabled{opacity:.6;cursor:default}
.primary{color:white;background:#006b63;margin-left:auto}
fieldset,.model{margin:10px 0;border:1px solid #d6e6e8;background:#f6fafa;padding:14px;border-radius:9px;min-width:0}
.fields,.cards{display:grid;grid-template-columns:1.25fr 1.1fr 1.1fr .8fr;gap:10px;margin-bottom:8px}
label{display:grid;gap:4px;align-items:center;font-size:13px}
.check{display:flex;margin:8px 0}
.check input{width:16px;height:16px;accent-color:#00776e}
.cards div{background:#e8f5f4;border-radius:8px;padding:12px;color:#285454;font-size:12px}
b{display:block;font-size:18px;color:#005c57;font-variant-numeric:tabular-nums}
.plot{padding:10px;border:1px solid #cce0e4;border-radius:8px}
svg{display:block;width:100%;margin-top:7px}
.warning,[role=alert]{color:#80461e;background:#fff3e4;padding:8px;border-radius:6px}
table{width:100%;border-collapse:collapse;background:white;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:7px;border-bottom:1px solid #d0e3e7}
.scroll{overflow:auto;max-height:300px}
footer{margin-top:12px}
@media(max-width:900px){.fields,.cards{grid-template-columns:repeat(2,minmax(0,1fr))}.scroll table{min-width:660px}}
dialog.print-dialog{width:min(980px,96vw);padding:0}
.print-dialog header{padding:12px 20px}
.print-dialog iframe{display:block;border:0;width:100%;height:78vh}
.changes{padding:12px 0}
.driver-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:10px 0}
.driver-grid div{background:#f1f6f8;border-radius:8px;padding:10px}
.up{color:#944514}
</style>
<style scoped src="./gasDesk.css"></style>
