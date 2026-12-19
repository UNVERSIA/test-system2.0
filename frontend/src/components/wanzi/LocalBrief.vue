<script setup lang="ts">
import {computed,ref,watch} from "vue"
import {summarize,topics,type Brief,type Evidence,type Topic} from "./brief"
const props=defineProps<{data:Brief;active?:string}>()
defineEmits<{locate:[e:Evidence]}>()
function displayStamp(value:string){
  if(props.data.kind!=="gateway"||!Number.isFinite(Date.parse(value)))return value
  return new Date(value).toLocaleString("zh-CN",{hour12:false})+" 本地"
}
const topic=ref<Topic>("review"),term=ref(""),limit=ref(12)
const answer=computed(()=>summarize(props.data,topic.value,term.value))
watch([topic,term],()=>limit.value=12)
function download(){
  const {title,counts,items}=answer.value
  const {kind,site,stamp,source}=props.data
  const report={schema:"wanzi-review-v1",kind,site,stamp,source,topic:topics[topic.value],filter:term.value,
    title,counts,items,scope:"对当前数据快照的规则汇总。数值按显示精度，仅供复核。"}
  const link=document.createElement("a")
  link.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}))
  link.download="wanzi-review.json"
  link.click()
  window.setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
</script>
<template>
<div class="brief" data-testid="local-brief">
  <div class="source">
    <div><small>烷仔　/　本地分析</small><h3>{{data.site}}</h3></div>
    <div class="stamp">{{displayStamp(data.stamp)}}<small :title="data.source">{{data.kind==='gateway'?data.source.replace(/([a-f0-9]{8})[a-f0-9]{12,}$/i,'$1…'):data.source}}</small></div>
  </div>
  <div class="choices">
    <button v-for="(label,key) in topics" :key="key" :aria-pressed="topic===key" @click="topic=key">{{label}}</button>
  </div>
  <div class="tools">
    <input v-model="term" type="search" aria-label="筛选复核依据" placeholder="输入单元、位号或状态，如沿用" maxlength="80"/>
    <button @click="download" :disabled="!answer.items.length">导出依据</button>
  </div>
  <div class="result">
    <strong aria-live="polite">{{answer.title}}</strong>
    <div class="chips"><span v-for="[label,count] in answer.counts" :key="label">{{label}}　{{count}}</span></div>
    <p v-if="topic==='methane'">气相与水中浓度分开列示，不能直接相加或据此计算排放总量。</p>
    <p v-else-if="data.kind==='gateway'">按本次采集检查汇总。复核值只提示读数变化，历史事件的签收与办结请查事件记录。</p>
    <p v-else>仅统计这一帧。告警和测点分开计数，同一测点可同时涉及两类。示范阈值不用于合规判断。</p>
  </div>
  <div class="rows">
    <article v-for="e in answer.items.slice(0,limit)" :key="e.id" :class="{issue:e.issue,chosen:e.tag&&e.tag===active}">
      <div class="row-head"><b>{{e.area}}　{{e.tag||e.name}}</b><strong>{{e.value}}</strong></div>
      <p v-if="e.tag">{{e.name}}</p>
      <p><em>{{e.reason}}</em>　{{e.quality}}　{{displayStamp(e.sample)}}</p>
      <div class="detail"><small>{{e.source}}</small><button v-if="e.unitId" @click="$emit('locate',e)">{{data.kind==='gateway'?'查看采样':'三维定位'}} ↗</button></div>
    </article>
    <button v-if="answer.items.length>limit" @click="limit+=12">查看更多依据</button>
  </div>
  <small>按本地规则汇总，未调用外部模型。导出仅含当前筛选的依据，按源数据权限保管。</small>
</div>
</template>
<style scoped>
.brief{color:#1e4154;background:white;font-size:14px;line-height:1.5;min-width:0;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.source,.tools,.choices,.row-head,.detail,.chips{display:flex;align-items:center;gap:8px;justify-content:space-between}
.source{background:linear-gradient(110deg,#11384c,#12645f);color:white;padding:16px 18px;border-radius:11px}
.source h3{font-size:18px;color:white!important;margin:2px 0 0}
.stamp{text-align:right;max-width:58%}
small{font-size:12px;color:#567283;display:block}
.source small{color:#d4f7f3!important}
.choices,.chips{justify-content:flex-start;flex-wrap:wrap;margin:12px 0}
.brief button,.brief input{font:inherit;color:#264e60;background:white;border:1px solid #cfdfe6;padding:7px 12px;border-radius:7px}
button{cursor:pointer}
button:disabled{opacity:.5}
.brief button[aria-pressed=true],.brief button:hover{color:white;background:#07766d}
input{flex:1;min-width:0}
.result{background:#eef6f8;border-radius:9px;padding:14px;margin-top:12px}
.result strong{font-size:17px}
.chips{margin:6px 0}
.chips span{background:white;color:#305c70;padding:2px 7px;font-size:12px;border-radius:5px}
p{font-size:13px;color:#486779;margin:4px 0}
.rows{max-height:43vh;overflow:auto;margin:8px 0;scrollbar-gutter:stable}
article{border-left:3px solid #43b7aa;border-bottom:1px solid #d7e5ea;padding:10px 14px;margin-bottom:6px}
article.issue{border-left-color:#da803d}
article.chosen{background:#e7f7f5}
em{font-style:normal;font-weight:600;color:#15786d}
.issue em{color:#ac4c17}
.row-head strong{white-space:nowrap}
.brief .detail button{flex:none;font-size:13px;padding:4px 9px;color:#087770;border:0;background:#e5f5f2}
</style>
