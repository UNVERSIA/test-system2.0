<script setup lang="ts">
import {computed} from 'vue'
import {names,fmt,type Rolling} from './outletReport'
const props=defineProps<{r:Rolling;cadence:number}>()
const pct=(n:number|null)=>n==null?'—':(n*100).toFixed(1)+'%'
const stamp=(s:string)=>new Date(s).toISOString().slice(5,16).replace('T',' ')
const top=computed(()=>props.r.folds.reduce((v,f)=>Math.max(v,f.high_values.threshold,
  f.predictions.reduce((m,p)=>Math.max(m,p.upper,p.actual),0)),0))
const graphs=computed(()=>props.r.folds.map((f,index)=>{
  const offset=index*229+57
  const start=Date.parse(f.test_start),span=Date.parse(f.test_end)-start
  const x=(s:string)=>+(offset+(span ? 213*(Date.parse(s)-start)/span : 106.5)).toFixed(2)
  const y=(v:number)=>+(155-127*v/(top.value||1)).toFixed(2)
  let band='',actual='',predicted='',misses='',isolated=''
  const rows=f.predictions
  for(let i=0;i<rows.length;i++){
    const p=rows[i],last=rows[i-1],px=x(p.timestamp)
    const linked=last&&Date.parse(p.timestamp)-Date.parse(last.timestamp)===props.cadence*1000
    if(linked){
      const prev=x(last.timestamp)
      band+='M'+prev+' '+y(last.upper)+'L'+px+' '+y(p.upper)+'V'+y(p.lower)+'L'+prev+' '+y(last.lower)+'Z'
    }else if(!rows[i+1]||Date.parse(rows[i+1].timestamp)-Date.parse(p.timestamp)!==props.cadence*1000){
      isolated+='M'+px+' '+y(p.lower)+'V'+y(p.upper)
      actual+='M'+px+' '+y(p.actual)+'h.1'
      predicted+='M'+px+' '+y(p.selected)+'h.1'
    }
    actual+=(linked?'L':'M')+px+' '+y(p.actual)
    predicted+=(linked?'L':'M')+px+' '+y(p.selected)
    if(p.actual>f.high_values.threshold&&p.selected<=f.high_values.threshold)misses+='M'+px+' '+y(p.actual)+'h.1'
  }
  return {offset,band,actual,predicted,misses,isolated,threshold:y(f.high_values.threshold)}
}))
</script>
<template>
<div class="rolling" data-testid="rolling-report">
  <div class="kpis">
    <div>不重复测试时刻<b>{{r.test_count}}</b></div>
    <div>区间回测覆盖<b>{{pct(r.coverage)}}</b></div>
    <div>平均宽度 · kg/h<b>{{fmt(r.mean_width)}}</b></div>
    <div>选模 MAE · kg/h<b>{{fmt(r.metrics.selected.mae)}}</b></div>
  </div>
  <h2>三轮单步预测 <small>kg CH₄/h　·　每轮独立时间轴</small></h2>
  <div class="keys"><span>公式估算</span><span>选中模型</span><span>误差区间</span><span>高值漏报</span><span>训练 P90</span></div>
  <svg viewBox="0 0 736 181" aria-label="三轮测试中估算值、预测值与校准区间">
    <g v-for="n in [0,.5,1]" :key="n">
      <text x="50" :y="159-n*127" text-anchor="end">{{Number((top*n).toPrecision(3))}}</text>
      <line x1="57" x2="729" :y1="155-n*127" :y2="155-n*127" stroke="#d6e6eb"/>
    </g>
    <g v-for="(g,i) in graphs" :key="i">
      <text :x="g.offset" y="16">第 {{i+1}} 轮　{{names[r.folds[i].selected]}}</text>
      <path :d="g.band" fill="#c5dfef" stroke="#c5dfef" stroke-width=".65"/>
      <path :d="g.isolated" stroke="#8abae3" stroke-width="3"/>
      <line :x1="g.offset" :x2="g.offset+213" :y1="g.threshold" :y2="g.threshold" stroke="#995b38" stroke-dasharray="4 3"/>
      <path :d="g.actual" fill="none" stroke="#00786e" stroke-width="2.4" stroke-linecap="round"/>
      <path :d="g.predicted" fill="none" stroke="#264386" stroke-width="1.8" stroke-linecap="round"/>
      <path :d="g.misses" stroke="#d3461d" stroke-width="6" stroke-linecap="round"/>
      <text :x="g.offset" y="175">{{stamp(r.folds[i].test_start)}}</text>
      <text :x="g.offset+213" y="175" text-anchor="end">{{stamp(r.folds[i].test_end)}}</text>
    </g>
  </svg>
  <p>时间为 UTC，断档不连线。每轮按历史误差选择方法，再用后一段绝对误差校准区间。目标覆盖 90%，实际有 {{r.covered}} / {{r.test_count}} 个公式估算值落入区间。时序相关和工况变化可能降低覆盖率。</p>
  <h2>各轮误差 <small>平均绝对误差 · kg CH₄/h，越小越好</small></h2>
  <table>
    <thead><tr><th>预测方法</th><th v-for="(_,i) in r.folds" :key="i">第 {{i+1}} 轮</th><th>合并</th></tr></thead>
    <tbody><tr v-for="(m,k) in r.metrics" :key="k">
      <td>{{names[k]}}</td><td v-for="(f,i) in r.folds" :class="{chosen:f.selected===k}" :key="i">{{fmt(f.metrics[k].mae)}}</td><td>{{fmt(m.mae)}}</td>
    </tr></tbody>
  </table>
  <p><template v-if="r.folds[0].timing">各轮剔除数（输入迟到 / 跨段结果迟到）　{{r.folds.map(f=>f.timing?.expired+' / '+f.timing?.unavailable_labels).join('　·　')}}</template><template v-else>绿色格为本轮选中方法。仅按采样时间回测，未核实到齐时间。</template></p>
  <table>
    <thead><tr><th>轮次</th><th>训练 / 选模 / 校准 / 测试</th><th>P90 · kg/h</th><th>区间覆盖率</th><th>漏报 / 高值数</th></tr></thead>
    <tbody><tr v-for="(f,i) in r.folds" :key="i"><td>第 {{i+1}} 轮</td>
      <td>{{f.train_count}} / {{f.selection_count}} / {{f.calibration_count}} / {{f.test_count}}</td>
      <td>{{fmt(f.high_values.threshold)}}</td><td>{{pct(f.coverage)}}</td>
      <td>{{f.high_values.counts.selected.missed}} / {{f.high_values.actual_count}}</td></tr></tbody>
  </table>
  <h2>高值识别 <small>各轮分别使用训练段 P90，共 {{r.hits+r.missed}} 个高值时刻</small></h2>
  <table>
    <thead><tr><th>比较口径</th><th>命中</th><th>漏报</th><th>误报</th><th>召回率</th></tr></thead>
    <tbody><tr v-for="(m,i) in [r,r.upper_check]" :key="i"><td>{{i?'区间上界超过 P90':'预测值超过 P90'}}</td><td>{{m.hits}}</td><td>{{m.missed}}</td><td>{{m.false_positives}}</td><td>{{pct(m.recall)}}</td></tr></tbody>
  </table>
  <div class="caution">本次改用上界后，漏报减少 {{r.missed-r.upper_check.missed}} 次，误报增加 {{r.upper_check.false_positives-r.false_positives}} 次。仅作回测比较，不能直接设为报警规则。三轮结果与单次留出的测试时段有重叠，不合并计数。</div>
</div>
</template>
<style scoped src="./rolling.css"></style>
