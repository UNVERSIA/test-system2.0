<script setup lang="ts">
import { computed } from 'vue'
const props = withDefaults(defineProps<{ points: { label: string; value: number }[]; secondary?: { label: string; value: number }[]; color?: string; height?: number }>(), { color: '#5bd6c5', height: 250, secondary: undefined })
const width = 900
const height = computed(() => props.height)
const allValues = computed(() => [...props.points.map(p => p.value), ...(props.secondary || []).map(p => p.value)])
const maximum = computed(() => Math.max(1, ...allValues.value))
const minimum = computed(() => Math.min(0, ...allValues.value))
function coordinates(items: { label: string; value: number }[]) {
  return items.map((item, index) => ({ ...item, x: 48 + index / Math.max(1, items.length - 1) * 820, y: 18 + (maximum.value - item.value) / Math.max(1, maximum.value - minimum.value) * (height.value - 70) }))
}
const primaryPoints = computed(() => coordinates(props.points))
const secondaryPoints = computed(() => coordinates(props.secondary || []))
const polyline = computed(() => primaryPoints.value.map(p => `${p.x},${p.y}`).join(' '))
const secondaryLine = computed(() => secondaryPoints.value.map(p => `${p.x},${p.y}`).join(' '))
const area = computed(() => primaryPoints.value.length ? `48,${height.value - 42} ${polyline.value} ${primaryPoints.value[primaryPoints.value.length - 1]?.x},${height.value - 42}` : '')
const ticks = computed(() => primaryPoints.value.filter((_, index) => index % Math.max(1, Math.floor(primaryPoints.value.length / 6)) === 0))
</script>
<template>
  <div class="trend-chart">
    <svg :viewBox="`0 0 ${width} ${height}`" role="img" aria-label="数据趋势图" preserveAspectRatio="none">
      <line v-for="index in 5" :key="index" x1="48" :x2="868" :y1="18 + (index - 1) * (height - 70) / 4" :y2="18 + (index - 1) * (height - 70) / 4" class="chart-grid" />
      <polygon v-if="!secondary?.length" :points="area" :fill="color" opacity=".09" />
      <polyline :points="polyline" fill="none" :stroke="color" stroke-width="3" vector-effect="non-scaling-stroke" />
      <polyline v-if="secondary?.length" :points="secondaryLine" fill="none" stroke="#e7b96b" stroke-width="2.5" stroke-dasharray="7 5" vector-effect="non-scaling-stroke" />
      <circle v-for="point in primaryPoints" :key="`p-${point.label}-${point.x}`" :cx="point.x" :cy="point.y" r="3" :fill="color"><title>{{ point.label }}：{{ point.value.toFixed(2) }}</title></circle>
      <text v-for="tick in ticks" :key="`t-${tick.label}-${tick.x}`" :x="tick.x" :y="height - 14" text-anchor="middle" class="chart-label">{{ tick.label }}</text>
      <text x="8" y="24" class="chart-value">{{ maximum.toFixed(0) }}</text><text x="8" :y="height - 45" class="chart-value">{{ minimum.toFixed(0) }}</text>
    </svg>
    <div v-if="secondary?.length" class="chart-legend"><span :style="{ background: color }" />历史排放<span class="secondary" />预测排放</div>
  </div>
</template>
