<script setup lang="ts">
import OutletOutlook from "./OutletOutlook.vue"
import RollingReport from "./RollingReport.vue"
import {computed} from "vue"
import {fmt,names,type Report} from "./outletReport"
const props=defineProps<{r:Report;filename:string}>()
const evaluation=computed(()=>props.r.evaluation)
const rolling=computed(()=>evaluation.value?.rolling?.status==='evaluated'?evaluation.value.rolling:null)
const extra=computed(()=>rolling.value&&props.r.outlook?1:0)
const sample=computed(()=>props.r.source_classification==='DEIDENTIFIED_DEMO'?'合成样例':'未核实上传')
const confirmed=computed(()=>props.r.parameters.confirmed_dry_absolute)
const stamp=(s:string)=>new Date(s).toISOString().slice(0,19).replace('T',' ')
const percent=(v:number|null)=>v===null?'—':(v*100).toFixed(1)+'%'
const minutes=(s:number)=>Number((s/60).toFixed(3))+' 分钟'
const signed=(v:number)=>(v>0?'+':'')+fmt(v)
const styles=['#087b77','#e48539','#516b9f']
const largest=computed(()=>Math.max(1e-12,...(props.r.change?.drivers||[]).map(d=>Math.abs(d.contribution))))
const plots=computed(()=>{
  const r=props.r
  function chart(start:string,end:string,rows:{timestamp:string;values:(number|null)[];connected:boolean}[],threshold?:number){
    const origin=Date.parse(start),span=Date.parse(end)-origin
    const max=Math.max(threshold||0,rows.reduce((peak,row)=>Math.max(peak,...row.values.map(v=>v??0)),0))
    const y=(n:number)=>+(146-128*n/(max||1)).toFixed(2)
    const x=(s:string)=>span?+(73+609*(Date.parse(s)-origin)/span).toFixed(2):377
    const lines=rows[0]?.values.map(()=>({line:'',dots:''}))||[]
    let intervals=''
    rows.forEach(({timestamp,values,connected},i)=>{
      const px=x(timestamp)
      if(connected)intervals+='M'+x(rows[i-1].timestamp)+' 13H'+px+'V151H'+x(rows[i-1].timestamp)+'Z'
      values.forEach((v,j)=>{
        if(v===null)return
        lines[j].line+=(connected?'L':'M')+px+' '+y(v)
        if(!connected&&!rows[i+1]?.connected)lines[j].dots+='M'+px+' '+y(v)+'h.01'
      })
    })
    const ticks=span?[0,.25,.5,.75,1]:[.5]
    return {max,lines,intervals,threshold:threshold===undefined?null:y(threshold),
      ticks:ticks.map(t=>({x:73+609*t,label:new Date(origin+t*span).toISOString().slice(5,16).replace('T',' ')}))}
  }
  const series=[chart(r.start,r.end,r.samples.map(row=>({timestamp:row.timestamp,values:[row.kg_ch4_h],connected:row.included})))]
  const e=r.evaluation
  if(e?.status==='evaluated')series.push(chart(e.test_start,e.test_end,e.predictions.map((p,i)=>({
    timestamp:p.timestamp,values:[p.actual,p.residual_forest,p.persistence],
    connected:i>0&&Date.parse(p.timestamp)-Date.parse(e.predictions[i-1].timestamp)===1000*e.cadence_seconds
  })),e.high_values.threshold))
  return series
})
const worst=computed(()=>{
  const rows=props.r.evaluation?.predictions||[]
  const error=(p:typeof rows[number])=>Math.abs(p.residual_forest-p.actual)
  return [...rows].sort((a,b)=>error(b)-error(a)).slice(0,3)
})
</script>

<template>
<main>
  <article v-for="(plot,i) in plots" :key="i">
    <header>
      <div>寻清问碳　 /　 {{i?'预测复核':'排口核算'}}</div>
      <div>{{sample}}　·　{{r.parameters.import_id.slice(0,8)}}</div>
    </header>
    <h1>{{i?'单步预测表现':confirmed?'单出口甲烷核算':'单出口采样覆盖检查'}}</h1>
    <div class="station">{{r.site}}　 /　 {{r.parameters.unit_id}}　 /　 出口 {{r.parameters.location}}</div>
    <p class="time">UTC　{{stamp(i&&evaluation?evaluation.test_start:r.start)}}　—　{{stamp(i&&evaluation?evaluation.test_end:r.end)}}</p>
    <section class="numbers" v-if="!i">
      <div>{{confirmed?'覆盖时段累计 · kg CH₄':'核算口径'}}<strong>{{confirmed?fmt(r.covered_kg_ch4):'未确认'}}</strong></div>
      <div>{{confirmed?'时间覆盖率':'候选覆盖率'}}<strong>{{percent(r.coverage)}}</strong></div>
      <div>有效时长<strong>{{minutes(r.covered_seconds)}}</strong></div>
      <div>合格时刻 / 总时刻<strong>{{r.valid_points}} / {{r.samples.length}}</strong></div>
    </section>
    <section class="numbers" v-else-if="evaluation">
      <div>预测步长<strong>{{evaluation.cadence_seconds}} 秒</strong></div>
      <div>训练 / 测试窗口<strong>{{evaluation.train_count}} / {{evaluation.test_count}}</strong></div>
      <div>训练 P90 · kg/h<strong>{{fmt(evaluation.high_values.threshold)}}</strong></div>
      <div>测试高值时刻<strong>{{evaluation.high_values.actual_count}}</strong></div>
    </section>
    <h2>{{i?'测试段流率对照':confirmed?'甲烷质量流率与覆盖时段':'时间覆盖与缺口'}} <small>{{confirmed?'kg CH₄/h':''}}</small></h2>
    <div class="legend" v-if="i">
      <span>公式估算</span><span>随机森林残差校正</span><span>持平基线</span>虚线为训练 P90
    </div>
    <div class="legend" v-else><span>{{confirmed?'有效区间':'候选区间'}}</span><span>未覆盖</span>最长允许间隔 {{r.parameters.max_gap_seconds}} 秒</div>
    <svg viewBox="0 0 736 182" xmlns="http://www.w3.org/2000/svg" role="img" :aria-label="i?'测试段预测对照':'核算区间趋势'">
      <rect x="73" y="13" width="609" height="138" fill="#ffe8cd"/>
      <path :d="plot.intervals" fill="#e5f5f1"/>
      <g v-for="n in [0,1,2,3,4]" :key="n">
        <line x1="73" x2="682" :y1="146-n*32" :y2="146-n*32" stroke="#bad6d6" stroke-width=".6"/>
        <text x="66" :y="150-n*32" text-anchor="end" v-if="confirmed&&(plot.max||n===0)">{{Number((plot.max*n/4).toPrecision(4))}}</text>
      </g>
      <text v-for="t in plot.ticks" :key="t.x" :x="t.x" y="170" text-anchor="middle">{{t.label}}</text>
      <line v-if="plot.threshold!==null" x1="73" x2="682" :y1="plot.threshold" :y2="plot.threshold" stroke="#944e45" stroke-dasharray="4 4"/>
      <g v-for="(p,k) in plot.lines" :key="k" fill="none" :stroke="styles[k]" stroke-linejoin="round">
        <path :d="p.line" :stroke-width="k===0?2.5:1.7" :stroke-dasharray="k===2?'5 2':'none'"/>
        <path :d="p.dots" stroke-linecap="round" stroke-width="5"/>
      </g>
    </svg>
    <template v-if="!i">
      <aside>
        <b>{{r.coverage===null?'无时间跨度':r.coverage===1?'时段完整':'存在未覆盖时段'}}　</b>
        <span v-for="(seconds,reason) in r.excluded_seconds" :key="reason">{{reason}} {{minutes(seconds)}}　</span>
        <br>总跨度 {{minutes(r.duration_seconds)}}，缺口不补零、不外推。批次质量 {{r.grade}}，隔离 {{r.quarantined_rows}} 行。
      </aside>
      <template v-if="r.change">
        <h2>最大相邻流率变化 <small>{{signed(r.change.delta)}} kg CH₄/h</small></h2>
        <p>{{stamp(r.change.start)}} 至 {{stamp(r.change.end)}}　·　{{fmt(r.change.from_rate)}} → {{fmt(r.change.to_rate)}} kg CH₄/h</p>
        <table>
          <thead><tr><th>公式输入</th><th>起点</th><th>终点</th><th>变化贡献 · kg/h</th><th>相对幅度</th></tr></thead>
          <tbody><tr v-for="d in r.change.drivers" :key="d.metric">
            <td>{{d.name}} · {{d.unit}}</td><td>{{fmt(d.before)}}</td><td>{{fmt(d.after)}}</td><td>{{signed(d.contribution)}}</td>
            <td><div class="bar"><i :style="{width:100*Math.abs(d.contribution)/largest+'%',background:d.contribution>0?'#c57735':'#147b78'}"></i></div></td>
          </tr></tbody>
        </table>
        <p>对四项输入的 24 种替换顺序取平均。贡献之和为流率变化，不能据此判定工艺原因。横条按贡献绝对值缩放。</p>
      </template>
      <p v-else>{{confirmed?'没有符合条件的相邻时段，无法估算累计质量。':'尚未确认干气、工况流量与绝压，只检查数据覆盖。'}}</p>
      <h2>核算边界与溯源</h2>
      <p>{{r.scope}}。{{confirmed?'使用理想气体近似和相邻端点梯形积分。':''}}{{evaluation?.reason}}</p>
      <p class="meta">文件　{{filename}}<br>批次　{{r.parameters.import_id}}　 /　版本　{{r.parameters.revision}}<br>SHA-256　{{r.source_sha256}}</p>
    </template>
    <template v-else-if="evaluation">
      <h2>误差与高值识别 <small>误差单位 kg CH₄/h</small></h2>
      <table>
        <thead><tr><th>方法</th><th>MAE</th><th>RMSE</th><th>偏差</th><th>漏报</th><th>误报</th><th>召回率</th></tr></thead>
        <tbody><tr v-for="(m,k) in evaluation.metrics" :key="k">
          <td>{{names[k]}}</td><td>{{fmt(m.mae)}}</td><td>{{fmt(m.rmse)}}</td><td>{{fmt(m.bias)}}</td>
          <td>{{evaluation.high_values.counts[k].missed}}</td><td>{{evaluation.high_values.counts[k].false_positives}}</td><td>{{percent(evaluation.high_values.counts[k].recall)}}</td>
        </tr></tbody>
      </table>
      <p>MAE 为平均绝对误差，RMSE 为均方根误差。偏差为预测减公式估算的均值。严格超过训练段第 90 百分位记为高值。召回率表示高值被识别的比例，无高值时留空。此界线仅用于回测。</p>
      <aside>残差森林的 MAE {{evaluation.better_than_both?'低于两种简单基线':'未同时低于两种简单基线'}}。相对变化森林{{evaluation.relative_better?'低于两种简单基线':'未同时低于两种简单基线'}}。一次时间留出无法证明跨厂或跨季节精度。</aside>
      <h2>残差森林误差最大的三个时刻</h2>
      <table><thead><tr><th>时刻 · UTC</th><th>公式估算</th><th>模型预测</th><th>预测减估算</th></tr></thead>
        <tbody><tr v-for="p in worst" :key="p.timestamp"><td>{{stamp(p.timestamp)}}</td><td>{{fmt(p.actual)}}</td><td>{{fmt(p.residual_forest)}}</td><td>{{signed(p.residual_forest-p.actual)}}</td></tr></tbody>
      </table>
      <p><template v-if="evaluation.timing">首读核对剔除输入迟到 {{evaluation.timing.expired}} 个、训练结果迟到 {{evaluation.timing.unavailable_labels}} 个。</template><template v-else>仅按采样时间回测，未核实到齐时间。</template>橙色表示测试窗口不连续。训练截止 {{stamp(evaluation.train_end)}} UTC。scikit-learn {{evaluation.sklearn}}，随机种子 {{evaluation.seed}}。</p>
    </template>
    <footer><span>{{r.formula}} · {{r.algorithm}}<br>生成时间 {{stamp(r.generated_at)}} UTC</span><b>{{i+1}}　/　{{plots.length+(rolling?1:0)+extra}}</b></footer>
  </article>
  <article v-if="rolling&&evaluation">
    <header><div>寻清问碳　 /　 时间验证</div><div>{{sample}}　·　{{r.parameters.import_id.slice(0,8)}}</div></header>
    <h1>滚动验证与误差区间</h1>
    <p>{{r.site}}　 /　 {{r.parameters.unit_id}}　 /　 出口 {{r.parameters.location}}　·　步长 {{evaluation.cadence_seconds}} 秒</p>
    <RollingReport :r="rolling" :cadence="evaluation.cadence_seconds"/>
    <footer><span>{{rolling.protocol}} · {{r.algorithm}}<br>生成时间 {{stamp(r.generated_at)}} UTC</span><b>3　/　{{3+extra}}</b></footer>
  </article>
  <article v-if="extra && r.outlook">
    <header><div>寻清问碳　 /　 多步预测</div><div>{{sample}}　·　{{r.parameters.import_id.slice(0,8)}}</div></header>
    <h1>各提前量的方法选择</h1>
    <p>{{r.site}}　 /　 {{r.parameters.unit_id}}　 /　 出口 {{r.parameters.location}}</p>
    <OutletOutlook :data="r.outlook" paper/>
    <footer><span>{{r.outlook.protocol}}　·　{{stamp(r.generated_at)}} UTC</span><b>4　/　4</b></footer>
  </article>
</main>
</template>
