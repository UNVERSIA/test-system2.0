<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import Plotly from 'plotly.js-dist-min'
const props = defineProps<{ values: { name: string; value: number }[] }>()
const host = ref<HTMLElement | null>(null)
let observer: ResizeObserver | undefined
function render() {
  if (!host.value) return
  const labels = ['进水与运行投入', ...props.values.map(item => item.name), '全厂甲烷排放']
  const last = labels.length - 1
  Plotly.react(host.value, [{
    type: 'sankey', orientation: 'h',
    node: { label: labels, color: ['#5c8da0', ...props.values.map((_, index) => ['#55cbbb', '#6bb4cc', '#d7b667', '#d68671', '#7fa37b', '#9d8eae'][index % 6]), '#e4ecef'], pad: 18, thickness: 18, line: { color: '#263d48', width: 1 } },
    link: { source: props.values.map((_, index) => [0, index + 1]).flat(), target: props.values.map((_, index) => [index + 1, last]).flat(), value: props.values.map(item => [Math.max(item.value, 0.001), Math.max(item.value, 0.001)]).flat(), color: 'rgba(82,190,180,.24)' },
  }], { height: 330, margin: { l: 8, r: 8, t: 12, b: 12 }, paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)', font: { color: '#c9dade', size: 12 } }, { displayModeBar: false, responsive: true })
}
onMounted(() => { render(); observer = new ResizeObserver(render); if (host.value) observer.observe(host.value) })
watch(() => props.values, render, { deep: true })
onUnmounted(() => { observer?.disconnect(); if (host.value) Plotly.purge(host.value) })
</script>
<template><div ref="host" class="sankey-chart" aria-label="甲烷排放桑基图" /></template>
