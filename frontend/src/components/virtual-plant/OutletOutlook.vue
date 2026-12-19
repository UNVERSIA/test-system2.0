<script setup lang="ts">
import RiskReview from './RiskReview.vue'
import {fmt,names,type Outlook} from './outletReport'
const verdict:Record<string,string>={early:'提前',late:'同步或滞后',already_high:'发出时已高',unknown:'起点未知',missed:'未触发'}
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
      <span>{{h.final?.timing?'设定提前':'提前'}} {{lead(h.seconds)}}</span>
      <template v-if="h.projection">
        <b>{{h.projection.value===null?'已过时':fmt(h.projection.value)}}</b>
        <span>{{names[h.chosen]}}</span>
        <p v-if="h.projection.remaining_s!==undefined">{{h.projection.remaining_s>0?'到齐后剩余 '+fmt(h.projection.remaining_s)+' 秒':'目标时刻已到，暂停外推'}}</p>
        <p v-if="h.projection.lower!==null">参考范围 {{fmt(h.projection.lower)}} – {{fmt(h.projection.upper)}}</p>
      </template>
      <p v-else>{{h.windows}} 个窗口 · {{h.reason}}</p>
    </div>
  </div>
  <p v-if="data.protocol==='gateway-availability-v1'">多步复核计入网关首读延迟，未扣计算和通知耗时。单步与滚动验证仍按采样时间。仅供回测，禁止用于报警或控制。</p>
  <p v-else>以归档末次采样为起点，未计入采集延迟。预测不计入排放总量，不用于安全预警或设备控制。</p>
  <details v-if="!data.reason" :open="paper">
    <summary>为什么选用这些方法？</summary>
    <p>每个提前量独立验证。森林须在前三轮每轮的平均绝对误差都低于持平和四次均值才入选，否则沿用两条基线中历史误差较低者。末段仅用于评估和估计误差范围。</p>
    <template v-for="h in data.items" :key="h.steps">
      <div class="evidence-row" v-if="h.projection">
        <strong>提前 {{lead(h.seconds)}}　·　{{stamp(h.projection.target)}} UTC</strong>
        <p v-if="h.final.timing">末段及时 {{h.final.timing.timely}} / {{h.final.count}}　·　过时 {{h.final.timing.expired}}　·　最少剩余 {{fmt(h.final.timing.min_remaining_s)}} 秒</p>
        <p v-if="!paper || !h.final.timing">残差森林胜 {{h.wins.residual_forest}} / 3 轮　·　相对变化森林胜 {{h.wins.relative_forest}} / 3 轮</p>
        <table><thead><tr><th>末段 MAE</th><th>持平</th><th>四次均值</th><th>残差森林</th><th>相对森林</th></tr></thead>
          <tbody><tr><td>{{h.final.count}} 个时刻</td>
            <td v-for="k in ['persistence','rolling_mean','residual_forest','relative_forest']" :key="k" :class="{active:k===h.chosen}">{{fmt(h.final.metrics[k].mae)}}</td>
          </tr></tbody>
        </table>
        <p>{{h.beat_both?'末段仍优于两条基线':h.chosen.includes('forest')?'末段未保持优势，暂不建议采用':'使用统计基线'}}　·　高值 {{h.final.high_values.actual_count}} 点，漏报 {{h.final.high_values.counts[h.chosen].missed}} 次，误报 {{h.final.high_values.counts[h.chosen].false_positives}} 次</p>
        <p>可复核事件 {{h.final.events.eligible}} 起　·　{{h.final.events.eligible ? '提前发现 '+h.final.events.methods[h.chosen].early+' 起' : '暂无提前识别证据'}}　·　起点未知 {{h.final.events.unknown}} 起　·　误触发 {{h.final.events.methods[h.chosen].false_starts}} 次</p>
      </div>
    </template>
    <p>绿色格为测试前选定的方法。高值按训练段第 90 百分位判定。连续超值合并，预测从低转高且目标落入事件、发出时尚未超值并早于首个高点才计提前。参考范围来自末段绝对误差，目标覆盖 90%，尚无后续独立样本验证。不同提前量的合格窗口可能不同。</p>
  </details>
  <details v-if="!paper && data.items.some(h=>h.final?.timing)" data-testid="arrival-review">
    <summary>扣除采集延迟后还剩多久？</summary>
    <p>末段每次取预测所需四轮采样中最晚的首读时间。到齐时已到目标时刻的记录算作过时。误差单位为 kg CH₄/h。</p>
    <table><thead><tr><th>设定</th><th>及时 / 总数</th><th>过时</th><th>最少剩余</th><th>平均剩余</th><th>及时部分 MAE</th></tr></thead>
      <tbody><template v-for="h in data.items" :key="h.steps">
        <tr v-if="h.final?.timing">
          <td>{{lead(h.seconds)}}</td>
          <td>{{h.final.timing.timely}} / {{h.final.count}}</td>
          <td>{{h.final.timing.expired}}</td>
          <td>{{fmt(h.final.timing.min_remaining_s)}} 秒</td>
          <td>{{fmt(h.final.timing.mean_remaining_s)}} 秒</td>
          <td>{{fmt(h.final.timing.timely_metrics?.[h.chosen]?.mae??null)}}</td>
        </tr>
      </template></tbody>
    </table>
    <p>负数表示滞后。及时部分只统计目标时刻前到齐的数据，不能代表全部样本。选模和训练仅使用各轮截止前已到齐的输入与目标。</p>
  </details>
  <details v-if="!paper && data.items.some(h=>h.projection)">
    <summary>逐次复核高值事件</summary>
    <p>只统计末段。断档或首行已经超值时，无法确认起点。＊表示边界不完整。提前量相对首次高值采样计算，负数表示滞后。P90 仅作统计对照。</p>
    <template v-for="h in data.items" :key="h.steps">
      <div v-if="h.projection" class="evidence-row">
        <strong>{{lead(h.seconds)}} · {{names[h.chosen]}}　P90 {{fmt(h.final.high_values.threshold)}} kg CH₄/h</strong>
        <p>误触发 {{h.final.events.methods[h.chosen].false_starts}}　重复 {{h.final.events.methods[h.chosen].duplicates}}　边界不明的信号 {{h.final.events.methods[h.chosen].uncertain}}</p>
        <p v-if="!h.final.events.episodes.length">末段没有高值事件</p>
        <div v-else style="overflow:auto;max-height:260px">
          <table><thead><tr><th>首个高点 UTC</th><th>点数</th><th>峰值</th><th>发出时间 UTC</th><th>提前秒数</th><th>结果</th></tr></thead>
            <tbody><tr v-for="r in h.final.events.episodes" :key="r.start">
              <td>{{stamp(r.start)}}{{r.left_unknown?'＊':''}}</td><td>{{r.samples}}{{r.right_unknown?'＊':''}}</td>
              <td>{{fmt(r.peak)}}</td><td>{{r.issued?stamp(r.issued):'—'}}</td>
              <td>{{r.lead_seconds??'—'}}</td><td :class="{active:r.status==='early'}">{{verdict[r.status]}}</td>
            </tr></tbody>
          </table>
        </div>
      </div>
    </template>
  </details>
  <details v-if="!paper && data.items.some(h=>h.projection)">
    <summary>高值概率实验 · 仅供回测</summary>
    <p>随机森林估计目标时刻超过训练段 P90 的概率。虚线为实验分数线，圆点为实际高值，空隙表示断档。分数未校准，不能用于报警。</p>
    <template v-for="h in data.items" :key="h.steps">
      <RiskReview v-if="h.projection" :h="h" />
    </template>
    <p>Brier 分数衡量预测概率与实际结果之间的均方误差，越低越好。基线始终使用训练段高值占比。点选曲线或用方向键复核。</p>
  </details>
</div>
</template>
<style src="./outlook.css"></style>
