<script setup lang="ts">
import {computed,ref,watch} from "vue"
import {fmt,names,type Report} from "./outletReport"
const props=defineProps<{data:NonNullable<Report["evaluation"]>}>()
defineEmits<{locate:[time:string]}>()
const method=ref<"residual_forest"|"relative_forest"|"persistence"|"rolling_mean">("residual_forest")
const rows=computed(()=>props.data.predictions)
const limit=computed(()=>props.data.high_values.threshold)
const series=computed(()=>{
  const ts=rows.value.map(r=>Date.parse(r.timestamp))
  const span=ts[ts.length-1]-ts[0]
  const top=Math.max(1e-9,limit.value,...rows.value.map(r=>Math.max(r.actual,r[method.value])))
  const y=(v:number)=>142-121*v/top
  const points=rows.value.map((r,i)=>{
    const pred=r[method.value],delta=pred-r.actual
    return {...r,pred,delta,x:span?12+696*(ts[i]-ts[0])/span:360,
      cmd:i&&ts[i]-ts[i-1]===props.data.cadence_seconds*1000?'L':'M',
      miss:r.actual>limit.value&&pred<=limit.value,
      falseAlarm:r.actual<=limit.value&&pred>limit.value}
  })
  const line=(key:"actual"|"pred")=>points.map(r=>r.cmd+r.x+','+y(r[key])+'h0').join(' ')
  return {points,y,actual:line("actual"),pred:line("pred"),
    worst:points.reduce((a,r,i)=>Math.abs(r.delta)>Math.abs(points[a].delta)?i:a,0)}
})
const index=ref(0)
watch(series,s=>index.value=s.worst,{immediate:true})
const point=computed(()=>series.value.points[index.value])
const misses=computed(()=>series.value.points.flatMap((r,i)=>r.miss?[i]:[]))
function select(e:PointerEvent){
  const box=(e.currentTarget as SVGElement).getBoundingClientRect()
  const x=(e.clientX-box.left)*720/box.width
  const p=series.value.points
  index.value=p.reduce((a,r,i)=>Math.abs(r.x-x)<Math.abs(p[a].x-x)?i:a,0)
}
const clock=(t:string)=>new Date(t).toISOString().slice(5,19).replace("T"," ")
</script>
<template>
<section class="trace" data-testid="forecast-trace">
  <header><strong>预测偏差追踪</strong>
    <select aria-label="追踪预测方法" v-model="method">
      <option v-for="(_,key) in data.metrics" :key="key" :value="key">{{names[key]}}</option>
    </select>
  </header>
  <div class="body">
    <div class="plot-area">
      <div class="legend"><span>━ 公式估算</span><span>━ 预测</span><span>┄ 训练 P90</span></div>
      <svg viewBox="0 0 720 169" preserveAspectRatio="none" @pointerdown="select" @pointermove="($event.pointerType==='mouse'||$event.buttons)&&select($event)" aria-label="测试段流率与预测对照">
        <path v-for="n in 5" :key="n" :d="'M12 '+(n*30-8)+'h696'" stroke="#294359"/>
        <path :d="'M12 '+series.y(limit)+'h696'" stroke="#ffbd75" stroke-dasharray="5 6"/>
        <path :d="series.actual" class="curve" stroke="#62edcf"/>
        <path :d="series.pred" class="curve" stroke="#96baff"/>
        <g v-for="r in series.points" :key="r.timestamp">
          <circle v-if="r.miss" :cx="r.x" :cy="series.y(r.actual)" r="4" fill="#ffb975"/>
          <path :d="'M'+r.x+' 154v9'" :stroke="r.delta>0?'#96baff':'#62edcf'" :opacity=".1+.9*Math.abs(r.delta)/(Math.abs(series.points[series.worst].delta)||1)" stroke-width="3"/>
        </g>
        <path :d="'M'+point.x+' 9V164'" stroke="white" stroke-dasharray="3 3"/>
        <circle :cx="point.x" :cy="series.y(point.actual)" r="4" fill="white"/>
        <circle :cx="point.x" :cy="series.y(point.pred)" r="4" fill="#96baff" stroke="white"/>
      </svg>
      <input type="range" min="0" :max="rows.length-1" v-model.number="index" aria-label="选择复核时刻" :aria-valuetext="clock(point.timestamp)+' UTC'"/>
      <div class="ends"><span>{{clock(rows[0].timestamp)}}</span><span>UTC</span><span>{{clock(rows[rows.length-1].timestamp)}}</span></div>
    </div>
    <div class="readout">
      <small>{{clock(point.timestamp)}} UTC</small>
      <strong>{{point.miss?'高值漏报':point.falseAlarm?'高值误报':point.delta>0?'预测偏高':point.delta<0?'预测偏低':'预测吻合'}}</strong>
      <div>{{fmt(Math.abs(point.delta))}} kg CH₄/h</div>
      <small>估算 {{fmt(point.actual)}}　预测 {{fmt(point.pred)}}</small>
      <button @click="$emit('locate',point.timestamp)">核对该次采样 ↗</button>
    </div>
  </div>
  <footer>
    <button @click="index=series.worst">最大偏差</button>
    <button :disabled="!misses.length" @click="index=misses.find(i=>i>index)??misses[0]">下一处漏报 · {{misses.length}}</button>
    <small>底部色带越深，偏差越大。高值线仅供回测。</small>
  </footer>
</section>
</template>
<style scoped>
.trace{background:linear-gradient(125deg,#112e43,#091b2b);color:#f3fbff;border-radius:18px;padding:18px;font:13px/1.55 system-ui;font-variant-numeric:tabular-nums;margin:14px 0;container-type:inline-size}
header,.legend,.ends,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,.ends{justify-content:space-between}
header strong{font-size:17px}
.body{display:grid;grid-template-columns:minmax(0,1fr) 225px;gap:22px;margin:16px 0}
.legend,.ends,.trace small{font-size:12px;color:#b8d0df}
.legend span:first-child{color:#62edcf}.legend span:nth-child(2){color:#96baff}.legend span:last-child{color:#ffbd75}
.trace svg{display:block;width:100%;height:155px;cursor:crosshair;touch-action:pan-y}
.curve{fill:none;stroke-width:2;vector-effect:non-scaling-stroke;stroke-linecap:round}
.trace input{width:100%;accent-color:#60dfc4;margin:0}
.readout{display:flex;flex-direction:column;justify-content:center;align-items:flex-start;gap:7px;background:#ffffff0b;border-radius:12px;padding:13px}
.readout strong{font-size:21px}
.trace button,.trace select{color:#e1f5ff;background:#18384d;border:1px solid #47657a;border-radius:9px;padding:7px 11px;cursor:pointer;font-size:13px;max-width:100%}
.trace .readout button{background:#78ead2;color:#0c2c36;border:none;margin-top:6px}
.trace button:disabled{opacity:.6;cursor:default}
@container(max-width:650px){.body{grid-template-columns:minmax(0,1fr);gap:12px}.ends{font-size:10px;gap:3px}.legend{gap:7px}.readout{gap:4px}.trace svg{height:130px}}
</style>
