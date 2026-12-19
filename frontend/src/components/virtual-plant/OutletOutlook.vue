<script setup lang="ts">
import {fmt,names,type Outlook} from './outletReport'
defineProps<{data:Outlook;paper?:boolean}>()
const stamp=(s:string)=>new Date(s).toISOString().slice(0,19).replace('T',' ')
const lead=(s:number)=>s%60?s+' 秒':s/60+' 分钟'
</script>
<template>
<div class="outlook" data-testid="outlook">
  <div class="outlook-title"><strong>批次末端试预测</strong>　{{stamp(data.origin)}} UTC　·　kg CH₄/h</div>
  <p v-if="data.reason">{{data.reason}}</p>
  <div v-else class="lead-grid">
    <div v-for="h in data.items" :key="h.steps">
      <span>提前 {{lead(h.seconds)}}</span>
      <template v-if="h.projection">
        <b>{{fmt(h.projection.value)}}</b>
        <span>{{names[h.chosen]}}</span>
        <p>参考范围 {{fmt(h.projection.lower)}} – {{fmt(h.projection.upper)}}</p>
      </template>
      <p v-else>{{h.windows}} 个窗口 · {{h.reason}}</p>
    </div>
  </div>
  <p>以归档末次采样为起点。预测不计入排放总量，不用于安全预警或设备控制。</p>
  <details v-if="!data.reason" :open="paper">
    <summary>为什么选用这些方法？</summary>
    <p>每个提前量独立验证。森林须在前三轮每轮的平均绝对误差都低于持平和四次均值才入选，否则沿用两条基线中历史误差较低者。末段仅用于评估和估计误差范围。</p>
    <template v-for="h in data.items" :key="h.steps">
      <div class="evidence-row" v-if="h.projection">
        <strong>提前 {{lead(h.seconds)}}　·　{{stamp(h.projection.target)}} UTC</strong>
        <p>残差森林胜 {{h.wins.residual_forest}} / 3 轮　·　相对变化森林胜 {{h.wins.relative_forest}} / 3 轮</p>
        <table><thead><tr><th>末段 MAE</th><th>持平</th><th>四次均值</th><th>残差森林</th><th>相对森林</th></tr></thead>
          <tbody><tr><td>{{h.final.count}} 个时刻</td>
            <td v-for="k in ['persistence','rolling_mean','residual_forest','relative_forest']" :key="k" :class="{active:k===h.chosen}">{{fmt(h.final.metrics[k].mae)}}</td>
          </tr></tbody>
        </table>
        <p>{{h.beat_both?'末段仍优于两条基线':h.chosen.includes('forest')?'末段未保持优势，暂不建议采用':'使用统计基线'}}　·　高值 {{h.final.high_values.actual_count}} 次，漏报 {{h.final.high_values.counts[h.chosen].missed}} 次，误报 {{h.final.high_values.counts[h.chosen].false_positives}} 次</p>
      </div>
    </template>
    <p>绿色格为测试前选定的方法。高值按训练段第 90 百分位判定。参考范围来自末段绝对误差，目标覆盖 90%，尚无后续独立样本验证。不同提前量的合格窗口可能不同。</p>
  </details>
</div>
</template>
<style src="./outlook.css"></style>
