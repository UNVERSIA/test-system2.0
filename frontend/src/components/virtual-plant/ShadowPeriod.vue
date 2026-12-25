<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {api} from '../../api'

type Stats={
  trend?:{n:number;fallback:number;high:number|null;methods:Record<string,{mae:number;hits:number|null;false_positive:number|null}>}
  unissued_observed:number;unissued_peak_kg_ch4_h:number|null
  high:null|{observed_high:number;unissued_high:number;unknown:number;paired_high:number;
    methods:Record<string,{hit:number;below:number;late:number;unavailable:number;
      paired_hit:number;paired_false_positive:number;false_positive:number;true_negative:number}>}
  due:number;issued:number;timely:number;off_grid:number;unissued:number;pending:number
  scored:number;missing:number;invalid:number;paired:number;eligible:number;incompatible:number
  mean_lead_s:number|null;min_lead_s:number|null
  metrics:Record<string,{mae:number;rmse:number;bias:number}>
}
type Rises={
  restart?:{gaps:number;high_on_return:number;low_origins:number;rises:number;unissued:number;late:number;timely:number
    recent:{returned:string;gap_steps:number;high_on_return:boolean
      first_rises:{target:string;history:number;status:string;actual:number;lead_s:number|null}[]}[]}
  paired?:{n:number;rises:number;warmup:number;disagreements:number
    methods:Record<string,{hit:number;false_positive:number}>
    recent:{target:string;lead_s:number;hybrid:number;adaptive:number;actual:number;high:boolean;weight:number;informative:number}[]}
  runs:number;eligible:number;left_unknown:number;right_unknown:number;
  methods:Record<string,{hit:number;below:number;late:number;unavailable:number;unissued:number;min_hit_lead_s:number|null}>;
  recent:Array<{start:string;end:string;samples:number;peak:number;left_unknown:boolean;right_unknown:boolean;outcomes:Record<string,string>}>}
const outcome:Record<string,string>={hit:'命中',below:'偏低',unissued:'未发',late:'提前不足',unavailable:'方法缺席'}
const riseMethod=ref('hybrid')
type Report={rises?:Rises|null;schema:string;site:string;location:string;synthetic:boolean;cadence_s:number;
  first_target:string;as_of:string;total:Stats;days:Array<Stats & {date:string}>}
const props=defineProps<{tag:string;revision:string;checked:string}>()
const names:Record<string,string>={adaptive:'自适应趋势（试验）',ses:'指数平滑',hybrid:'森林与持平组合',persistence:'持平',rolling_mean:'四次均值',residual_forest:'残差森林',relative_forest:'相对森林'}
const panel=ref<HTMLDialogElement>()
const data=ref<Report>(),error=ref(''),busy=ref(false)
const today=()=>new Date(Date.parse(props.checked)+8*3600000).toISOString().slice(0,10)
const start=ref(''),end=ref(''),lead=ref(0)
const high=ref<number|''>('')
const restart=computed(()=>data.value?.rises?.restart)
const paired=computed(()=>data.value?.rises?.paired)
const totals=computed(()=>data.value?.total)
const ratio=(n:number,d:number)=>d?(n*100/d).toFixed(1)+'%':'—'
const fmt=(x:number|null)=>x===null?'—':Number(x.toPrecision(5))
const stamp=(s:string)=>new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
watch([start,end,lead,high],()=>{data.value=undefined;error.value=''}, {flush:'sync'})
function open(){
  end.value=today()
  start.value=new Date(Date.parse(end.value)-6*86400000).toISOString().slice(0,10)
  panel.value?.showModal()
  void load()
}
async function load(){
  if(busy.value)return
  data.value=undefined
  error.value=''
  const gap=Date.parse(end.value)-Date.parse(start.value)
  if(!(gap>=0 && gap<31*86400000) || !Number.isInteger(lead.value)||lead.value<0||lead.value>86400){
    error.value='请选择连续 1 至 31 天，最低提前量为 0 至 86400 的整数秒。'
    return
  }
  if(high.value!=='' && (!Number.isFinite(high.value)||high.value<=0)){
    error.value='高值线应大于零，留空可跳过高值复核。'
    return
  }
  busy.value=true
  try{
    const r=await api.post<Report>('/virtual-plant/monitor/shadow-period',{
      revision:props.revision,tag:props.tag,start:start.value,end:end.value,min_lead_s:lead.value,high_kg_ch4_h:high.value===''?null:high.value})
    if(r.data.schema!=='shadow-period-v1')throw new Error()
    data.value=r.data
  }catch(e:any){
    const detail=e.response?.data?.detail
    error.value=typeof detail==='string'?detail:'复核失败，请核对日期、台账及服务状态。'
  }finally{busy.value=false}
}
function save(){
  const url=URL.createObjectURL(new Blob([JSON.stringify(data.value,null,2)],{type:'application/json'}))
  const a=document.createElement('a')
  a.href=url
  a.download='shadow-'+start.value+'-'+end.value+'.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>
<template>
  <button class="period-link" @click="open">按日期复核试预测　↗</button>
  <Teleport to="body">
    <dialog class="period" aria-label="试预测期间复核" ref="panel">
      <header><div><small>只读试预测　/　北京时间</small><h2>期间复核</h2></div>
        <button @click="panel?.close()">关闭</button></header>
      <form @submit.prevent="load">
        <label>起始日期<input type="date" v-model="start" :disabled="busy" required></label>
        <label>结束日期<input type="date" v-model="end" :disabled="busy" required></label>
        <label>最低提前量（秒）<input type="number" min="0" max="86400" v-model.number="lead" :disabled="busy" required></label>
        <label>复核高值线（kg CH₄/h）<input type="number" step="any" min="0" placeholder="选填，非报警限值" v-model.number="high" :disabled="busy"></label>
        <button class="primary" :disabled="busy">{{busy?'统计中…':'生成报告'}}</button>
        <button type="button" v-if="data" @click="save">导出 JSON</button>
      </form>
      <p v-if="error" role="alert">{{error}}</p>
      <template v-if="data && totals">
        <p>{{data.site}}　·　{{data.location}}　·　{{data.synthetic?'合成数据':'网关记录'}}　·　每 {{data.cadence_s}} 秒一期</p>
        <div class="cards">
          <article>按期发出率<b>{{ratio(totals.issued,totals.due)}}</b>已发 {{totals.issued}} / 应发 {{totals.due}}</article>
          <article>达到提前量<b>{{totals.timely}} 期</b>平均提前 {{fmt(totals.mean_lead_s)}} 秒</article>
          <article>已核对<b>{{totals.scored}} 期</b>待核对 {{totals.pending}} · 缺报 {{totals.missing}} · 无效 {{totals.invalid}}</article>
          <article>用于比较<b>{{totals.eligible}} 期</b>四法共同核对 {{totals.paired}} 期</article>
        </div>
        <p>首个计划目标 {{stamp(data.first_target)}}　·　统计截至 {{stamp(data.as_of)}}　·　未发 {{totals.unissued}}　计划外 {{totals.off_grid}}　版本不符 {{totals.incompatible}}</p>
        <p>未发期中有核算记录 {{totals.unissued_observed}} 期 · 其中最高 {{fmt(totals.unissued_peak_kg_ch4_h)}} kg CH₄/h</p>
        <section v-if="data.rises" class="risk rises">
          <h3>首次升高　<small>连续高值 {{data.rises.runs}} 段 · 起点可核对 {{data.rises.eligible}} 段</small></h3>
          <details>
            <summary>展开首期预测与高值段记录</summary>
            <p>仅核对前一期有有效低值的起点。起点不明 {{data.rises.left_unknown}} 段，结束不明 {{data.rises.right_unknown}} 段。缺测会断开区段，后续高值命中不补记首期。</p>
            <div class="scroll"><table>
              <thead><tr><th>方法</th><th>首期命中</th><th>偏低</th><th>提前不足</th><th>方法缺席</th><th>未发</th><th>最短命中提前量（秒）</th></tr></thead>
              <tbody><tr v-for="(m,key) in data.rises.methods" :key="key">
                <td>{{names[key]}}</td><td>{{m.hit}} / {{data.rises.eligible}}</td><td>{{m.below}}</td><td>{{m.late}}</td>
                <td>{{m.unavailable}}</td><td>{{m.unissued}}</td><td>{{fmt(m.min_hit_lead_s)}}</td>
              </tr></tbody>
            </table></div>
            <p>提前量截至首次高值采样，实际升高时间未知。旧记录没有新版方法时计入方法缺席。</p>
            <details v-if="restart?.gaps" data-testid="restart-audit">
              <summary>断档恢复 {{restart.gaps}} 次 · 恢复初期升高 {{restart.rises}} 次 · 未发预测 {{restart.unissued}} 次</summary>
              <p>恢复首期已高 {{restart.high_on_return}} 次，起点未知。恢复后仅有 1 至 3 期连续记录且前值低于复核线的目标共 {{restart.low_origins}} 期。升高时及时发出 {{restart.timely}} 次，提前不足 {{restart.late}} 次。及时发出仅表示有预测可查。</p>
              <p>按有效核算记录判断断档，可能涉及缺测、无效或不兼容记录。只列最近 {{restart.recent.length}} 次恢复。</p>
              <div class="scroll"><table>
                <thead><tr><th>恢复时间</th><th>间断期数</th><th>恢复首期</th><th>初期升高与预测覆盖</th></tr></thead>
                <tbody><tr v-for="r in restart.recent" :key="r.returned">
                  <td>{{stamp(r.returned)}}</td><td>{{r.gap_steps}}</td><td>{{r.high_on_return?'已高':'低于复核线'}}</td>
                  <td><span v-if="!r.first_rises.length">未观察到</span>
                    <div v-for="a in r.first_rises" :key="a.target">{{stamp(a.target)}} · 此前连续 {{a.history}} 期 · {{a.status==='timely'?'及时发出':a.status==='late'?'提前不足':'未发'}}</div>
                  </td>
                </tr></tbody>
              </table></div>
            </details>
            <section v-if="paired" class="pairs" data-testid="rise-pairs">
              <h4>同一时刻对照 · {{paired.n}} 期</h4>
              <p v-if="!paired.n">缺少两种方法都及时发出且前一期为有效低值的记录。旧预测不补算。</p>
              <template v-else>
                <p>两种方法均达到提前量要求。自适应趋势根据近期增量学习，样本不足时沿用上次读数，共 {{paired.warmup}} 期。</p>
                <div class="pair-grid">
                  <article v-for="(m,key) in paired.methods" :key="key">
                    <strong>{{names[key]}}</strong>
                    <span>首次命中 {{paired.rises?m.hit+' / '+paired.rises:'—'}}</span>
                    <meter v-if="paired.rises" :max="paired.rises" :value="m.hit" :aria-label="names[key]+'首次命中'"></meter>
                    <small>持续低值误报 {{paired.n>paired.rises?m.false_positive+' / '+(paired.n-paired.rises):'—'}}</small>
                  </article>
                </div>
                <details v-if="paired.disagreements">
                  <summary>判断不同 {{paired.disagreements}} 期 · 最近 {{paired.recent.length}} 期</summary>
                  <p>预测与核算值单位均为 kg CH₄/h。少于 8 个有效变化样本时不拟合权重。</p>
                  <div class="scroll"><table>
                    <thead><tr><th>目标时间</th><th>提前秒数</th><th>森林与持平组合</th><th>自适应趋势</th><th>趋势权重</th><th>核算值</th></tr></thead>
                    <tbody><tr v-for="r in paired.recent" :key="r.target">
                      <td>{{stamp(r.target)}}</td><td>{{fmt(r.lead_s)}}</td><td>{{fmt(r.hybrid)}}</td><td>{{fmt(r.adaptive)}}</td>
                      <td>{{r.informative<8?'样本不足 · '+r.informative+'/8':fmt(r.weight)}}</td><td>{{fmt(r.actual)}} · {{r.high?'升高':'仍低'}}</td>
                    </tr></tbody>
                  </table></div>
                </details>
              </template>
            </section>
            <label>最近 {{data.rises.recent.length}} 段　
              <select v-model="riseMethod"><option v-for="(_,key) in data.rises.methods" :key="key" :value="key">{{names[key]}}</option></select>
            </label>
            <div class="scroll"><table>
              <thead><tr><th>首个高值</th><th>最后高值</th><th>期数</th><th>峰值 kg CH₄/h</th><th>首期结果</th></tr></thead>
              <tbody><tr v-for="r in data.rises.recent" :key="r.start">
                <td>{{stamp(r.start)}}</td><td>{{stamp(r.end)}}{{r.right_unknown?' · 未见回落':''}}</td>
                <td>{{r.samples}}</td><td>{{fmt(r.peak)}}</td><td>{{r.left_unknown?'起点不明':outcome[r.outcomes[riseMethod]]}}</td>
              </tr></tbody>
            </table></div>
          </details>
        </section>
        <section v-if="totals.high" class="risk">
          <h3>高值复核　<small>核算值 ≥ {{high}} kg CH₄/h · 按期计数</small></h3>
          <p>确认高值 {{totals.high.observed_high}} 期，其中未发 {{totals.high.unissued_high}} 期。另有 {{totals.high.unknown}} 期无法核对，不计入高低判断。</p>
          <div class="scroll"><table>
            <thead><tr><th>方法</th><th>及时命中</th><th>判断偏低</th><th>提前不足</th><th>方法缺席</th><th>误报</th></tr></thead>
            <tbody><tr v-for="(m,key) in totals.high.methods" :key="key">
              <td>{{names[key]}}</td><td>{{m.hit}} / {{totals.high.observed_high}}</td>
              <td>{{m.below}}</td><td>{{m.late}}</td><td>{{m.unavailable}}</td><td>{{m.false_positive}}</td>
            </tr></tbody>
          </table></div>
          <small>命中分母含未发期。误报仅统计提前量达标且核算值低于高值线的时段。连续高值逐期计数。</small>
          <details><summary>四法同条件比较 · {{totals.eligible}} 期</summary>
            <table><thead><tr><th>方法</th><th>高值命中率</th><th>低值误报率</th></tr></thead>
              <tbody><tr v-for="(m,key) in totals.high.methods" :key="key"><td>{{names[key]}}</td>
                <td>{{ratio(m.paired_hit,totals.high.paired_high)}}</td>
                <td>{{ratio(m.paired_false_positive,totals.eligible-totals.high.paired_high)}}</td></tr></tbody>
            </table>
            <small>共同高值 {{totals.high.paired_high}} 期 · 共同低值 {{totals.eligible-totals.high.paired_high}} 期 · 无样本显示 —</small>
          </details>
        </section>
        <section>
          <details v-if="totals.trend?.n" class="trend">
            <summary>趋势对照 · {{totals.trend.n}} 期 · 组合回退 {{totals.trend.fallback}} 期</summary>
            <p>仅比较发出时已记录新方法、核算有效且满足提前量的目标。组合优先用残差森林，缺少结果时沿用最近有效值。</p>
            <div class="scroll"><table>
              <thead><tr><th>方法</th><th>平均绝对误差（kg CH₄/h）</th><th v-if="totals.high">高值命中</th><th v-if="totals.high">误报</th></tr></thead>
              <tbody><tr v-for="(m,key) in totals.trend.methods" :key="key">
                <td>{{names[key]}}</td><td>{{fmt(m.mae)}}</td>
                <td v-if="totals.high">{{m.hits}} / {{totals.trend.high}}</td><td v-if="totals.high">{{m.false_positive}}</td>
              </tr></tbody>
            </table></div>
          </details>
          <h3>每日按期发出率</h3>
          <div class="bars">
            <div v-for="day in data.days" :style="{background:day.due?undefined:'transparent'}" :key="day.date" :title="day.date+' · '+day.issued+' / '+day.due">
              <i :style="{height:day.due?day.issued/day.due*100+'%':'0%'}"></i>
            </div>
          </div>
          <div class="axis"><small>{{start}}</small><small>绿色为已发，米色为未发，无计划时留空</small><small>{{end}}</small></div>
          <h3>同一批目标的误差　<small>kg CH₄/h</small></h3>
          <table v-if="totals.eligible">
            <thead><tr><th>方法</th><th>平均绝对误差</th><th>均方根误差</th><th>平均偏差</th></tr></thead>
            <tbody><tr v-for="(m,key) in totals.metrics" :key="key">
              <td>{{names[key]}}</td><td>{{fmt(m.mae)}}</td><td>{{fmt(m.rmse)}}</td><td>{{fmt(m.bias)}}</td>
            </tr></tbody>
          </table>
          <p v-else>没有同时满足四种方法、有效核对和提前量的样本，暂不比较误差。</p>
          <details><summary>逐日明细</summary>
            <div class="scroll"><table>
              <thead><tr><th>目标日期</th><th>应发</th><th>已发</th><th>未发</th><th>达到提前量</th><th>已核对</th><th>用于比较</th></tr></thead>
              <tbody><tr v-for="d in data.days" :key="d.date"><td>{{d.date}}</td><td>{{d.due}}</td><td>{{d.issued}}</td><td>{{d.unissued}}</td><td>{{d.timely}}</td><td>{{d.scored}}</td><td>{{d.eligible}}</td></tr></tbody>
            </table></div>
          </details>
        </section>
        <p>按目标日汇总，首期之前与尚未到期的时段不计。提前量从本机准备写入算起，未扣通知耗时。偏差为预测减核算。仅评估单出口，禁止用于安全报警或控制。</p>
      </template>
    </dialog>
  </Teleport>
</template>
<style scoped>
.rises select{padding:6px 12px;border:1px solid #bdd3cb;border-radius:12px;background:white;color:inherit}.rises .scroll{margin-top:8px}.trend{margin-bottom:18px;padding:0 12px 12px;border:1px solid #d6e6e2;border-radius:14px}.trend table{white-space:nowrap}.risk{margin-bottom:12px;border-left:4px solid #278573}.risk table{white-space:nowrap}.risk small{line-height:1.7}
.period-link{margin-top:12px}
.period{background:#f5f4ef;color:#20323b;width:min(960px,94vw);max-width:none;max-height:92dvh;box-sizing:border-box;border:0;border-radius:24px;padding:24px;font-size:14px;font-variant-numeric:tabular-nums}
.period::backdrop{background:#14232778;backdrop-filter:blur(5px)}
header,.axis,form{display:flex;align-items:center;justify-content:space-between;gap:10px}
form{justify-content:flex-start;align-items:end;flex-wrap:wrap;margin-top:12px}
h2,h3{margin:4px 0 10px;color:inherit}
label,small,p{color:#4c636b;font-size:13px}
p{line-height:1.6}
button,input{font:inherit;border:0;background:white;color:inherit;border-radius:18px;padding:10px 14px}
button,summary{cursor:pointer}
input{display:block;margin-top:6px;width:164px;box-sizing:border-box}
button.primary,.cards article:first-child{background:#223037;color:white}
.cards,.bars{display:flex;gap:10px}
article,section{border-radius:16px;padding:16px;background:white}
article{flex:1;font-size:12px}
b{display:block;font-size:26px;font-weight:500;margin:6px 0}
.bars{height:54px;gap:4px}
.bars div{flex:1;display:flex;align-items:flex-end;background:#e4d5bc;border-radius:5px;overflow:hidden}
.bars i{width:100%;background:#278573}
.axis{margin:6px 0 18px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px;border-bottom:1px solid #edf0ee;text-align:right}
th:first-child,td:first-child{text-align:left}
summary{margin-top:12px;color:#17685e}
.scroll{max-height:200px;overflow:auto}
@media(max-width:700px){.cards{display:grid;grid-template-columns:1fr 1fr}.period{padding:14px}.period input{width:140px}th,td{padding:4px}}
.pairs{background:#f1f5f3;margin:12px 0}
.pairs h4{margin:0}
.pair-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.pair-grid article{display:grid;gap:6px;min-width:0}
.pair-grid strong{color:#17685e;font-size:14px}
.pair-grid span{font-size:17px;font-weight:600}
.pair-grid meter{width:100%;height:12px}
.pairs table{min-width:660px;background:white}
@media(max-width:540px){.pair-grid{grid-template-columns:1fr}.pairs{padding:10px}}
</style>
