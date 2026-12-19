<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {api} from '../../api'

type Stats={
  due:number;issued:number;timely:number;off_grid:number;unissued:number;pending:number
  scored:number;missing:number;invalid:number;paired:number;eligible:number;incompatible:number
  mean_lead_s:number|null;min_lead_s:number|null
  metrics:Record<string,{mae:number;rmse:number;bias:number}>
}
type Report={schema:string;site:string;location:string;synthetic:boolean;cadence_s:number;
  first_target:string;as_of:string;total:Stats;days:Array<Stats & {date:string}>}
const props=defineProps<{tag:string;revision:string;checked:string}>()
const names:Record<string,string>={persistence:'持平',rolling_mean:'四次均值',residual_forest:'残差森林',relative_forest:'相对森林'}
const panel=ref<HTMLDialogElement>()
const data=ref<Report>(),error=ref(''),busy=ref(false)
const today=()=>new Date(Date.parse(props.checked)+8*3600000).toISOString().slice(0,10)
const start=ref(''),end=ref(''),lead=ref(0)
const totals=computed(()=>data.value?.total)
const ratio=(n:number,d:number)=>d?(n*100/d).toFixed(1)+'%':'—'
const fmt=(x:number|null)=>x===null?'—':Number(x.toPrecision(5))
const stamp=(s:string)=>new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
watch([start,end,lead],()=>{data.value=undefined;error.value=''}, {flush:'sync'})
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
  busy.value=true
  try{
    const r=await api.post<Report>('/virtual-plant/monitor/shadow-period',{
      revision:props.revision,tag:props.tag,start:start.value,end:end.value,min_lead_s:lead.value})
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
        <section>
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
</style>
