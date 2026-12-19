<script setup lang="ts">
import {computed,ref} from 'vue'
import {fmt,type Horizon} from './outletReport'
const props=defineProps<{h:Horizon}>()
const risk=computed(()=>props.h.final.risk)
const rows=computed(()=>props.h.final.predictions)
const index=ref(0)
const row=computed(()=>rows.value[index.value]??rows.value[0])
const pct=(p:number)=>(p*100).toFixed(1)+'%'
const stamp=(s:string)=>new Date(s).toISOString().slice(0,19).replace('T',' ')
const scale=computed(()=>{
  const start=Date.parse(rows.value[0].timestamp)
  const span=Date.parse(rows.value[rows.value.length-1].timestamp)-start
  const cadence=props.h.seconds*1000/props.h.steps
  return rows.value.map((r,i)=>{
    const t=Date.parse(r.timestamp)
    return {x:5+590*(t-start)/span, gap:!i||t-Date.parse(rows.value[i-1].timestamp)!==cadence}
  })
})
const curve=computed(()=>{
  const s=risk.value
  if(s.status!=='evaluated')return ''
  return scale.value.map(({x,gap},i)=>(gap?'M':'L')+x+' '+(84-80*s.scores[i])).join(' ')
})
function pick(e:MouseEvent){
  const rect=(e.currentTarget as SVGElement).getBoundingClientRect()
  const x=600*(e.clientX-rect.left)/rect.width
  index.value=scale.value.reduce((a,b,i)=>Math.abs(b.x-x)<Math.abs(scale.value[a].x-x)?i:a,0)
}
</script>
<template>
<section class="risk-review evidence-row">
  <strong>{{h.seconds%60?h.seconds+' 秒':h.seconds/60+' 分钟'}} · 分类森林</strong>
  <p v-if="risk.status==='insufficient'">训练段仅 {{risk.positives}} 个高值点，暂停评估</p>
  <template v-else>
    <p>Brier {{risk.brier.toFixed(4)}}　基线 {{risk.baseline_brier.toFixed(4)}}　{{risk.brier<risk.baseline_brier?'本段误差较低':'未优于基线'}}</p>
    <p>{{risk.eligible?'提前 '+risk.early+' / '+risk.eligible+' 起':'暂无可评事件'}}　误触发 {{risk.false_starts}} 次　·　{{risk.signals}} 个信号点中 {{risk.false_points}} 个误报</p>
    <svg viewBox="0 0 600 90" preserveAspectRatio="none" @click="pick" role="img" aria-label="末段高值概率与实际高点">
      <path :d="'M5 '+(84-80*risk.cutoff)+'h590'" stroke="#af6b29" stroke-dasharray="5 4"/>
      <path :d="curve" stroke="#047c7a" stroke-width="2" fill="none"/>
      <template v-for="(r,i) in rows" :key="r.timestamp">
        <circle v-if="r.actual>risk.threshold" :cx="scale[i].x" cy="6" r="3" fill="#ae4819"/>
        <circle v-if="scale[i].gap" :cx="scale[i].x" :cy="84-80*risk.scores[i]" r="2" fill="#047c7a"/>
      </template>
      <path :d="'M'+(scale[index]?.x??5)+' 0v90'" stroke="#153945"/>
      <circle :cx="scale[index]?.x??5" :cy="84-80*(risk.scores[index]??risk.scores[0])" r="4" fill="#153945"/>
    </svg>
    <input type="range" v-model.number="index" min="0" :max="rows.length-1" aria-label="按采样点复核" />
    <p aria-live="polite">{{stamp(row.timestamp)}} UTC　·　分数 {{pct(risk.scores[index]??risk.scores[0])}} / 线 {{pct(risk.cutoff)}}　·　观测 {{fmt(row.actual)}} kg CH₄/h {{row.actual>risk.threshold?'（高值）':''}}</p>
  </template>
</section>
</template>
<style scoped>
.risk-review svg{width:100%;height:90px;background:#edf5f6;border-radius:8px;cursor:crosshair}
.risk-review input{display:block;width:100%;accent-color:#047c7a}
</style>
