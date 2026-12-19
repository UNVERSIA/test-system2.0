<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { api } from "../../api";
import { useVirtualPlantStore } from "../../stores/virtualPlant";
import { reading } from "./reading";
type Sample = {timestamp:string; value:number|null; unit:string|null; source_row:number; quality_code:string};
const store = useVirtualPlantStore();
const samples = ref<Sample[]>([]);
const message = ref("");
watch([() => store.state?.replay?.session_id, () => store.state?.replay?.index,
  () => store.selectedSensorId], async ([session,,point],_,cleanup) => {
  samples.value = [];
  message.value = "";
  if (!session || !point) return;
  const request = new AbortController();
  cleanup(() => request.abort());
  try {
    const {data} = await api.get("/virtual-plant/ingestion/replay/points/" + encodeURIComponent(point),
      {params:{session_id: session, limit: 120}, signal:request.signal});
    if (request.signal.aborted || Date.parse(data.as_of) !== Date.parse(store.state?.timestamp || "")) return;
    samples.value = data.records;
  } catch { if (!request.signal.aborted) message.value = "测点采样读取失败"; }
}, {immediate:true});
const time = (value:string) => new Date(value).toLocaleString("zh-CN",{hour12:false});
const numeric = computed(() => samples.value.filter((s): s is Sample & {value:number} => s.value != null));
const chart = computed(() => {
  const points = numeric.value;
  if (!points.length || new Set(points.map(row => row.unit)).size > 1) return null;
  const lo = Math.min(...points.map(row=>row.value)), hi = Math.max(...points.map(row=>row.value));
  const start = Date.parse(samples.value[0].timestamp);
  const end = Date.parse(store.state!.timestamp!);
  const x = (t:string) => end === start ? 450 : 70 + 750 * (Date.parse(t)-start)/(end-start);
  return {lo,hi,unit:points[0].unit, dots: points.map(row => ({
    x:x(row.timestamp), y:hi===lo ? 49 : 82 - 66 * (row.value-lo)/(hi-lo),
    color:["BAD","FAULT","INVALID"].includes(row.quality_code.trim().toUpperCase()) ? "#bc4246" : "#007972",
    title:time(row.timestamp)+" · "+reading(row.value)+" "+row.unit+" · "+row.quality_code+" · 第 "+row.source_row+" 行",
  }))};
});
</script>
<template>
  <section data-testid="point-history" class="point-history">
    <strong>{{ store.selectedSensor?.name }} · 原始采样</strong>
    <span>最近 {{ samples.length }} 条 · 缺测 {{ samples.length - numeric.length }} 条 · 沿用值不重复绘制</span>
    <svg v-if="chart" viewBox="0 0 900 110" role="img" aria-label="按实际采样时刻分布的测点读数">
      <line v-for="y in [16,49,82]" x1="65" x2="825" :y1="y" :y2="y" stroke="#bdd6db" />
      <text x="4" y="18">{{ reading(chart.hi) }}</text>
      <text v-if="chart.lo !== chart.hi" x="4" y="86">{{ reading(chart.lo) }}</text>
      <text x="4" y="51">{{ chart.unit }}</text>
      <text x="68" y="104">{{ time(samples[0].timestamp) }}</text>
      <text x="820" y="104" text-anchor="end">{{ time(store.state!.timestamp!) }}</text>
      <circle v-for="(dot,i) in chart.dots" :key="i" :cx="dot.x" :cy="dot.y" r="4" :fill="dot.color"><title>{{ dot.title }}</title></circle>
    </svg>
    <p v-else>{{ message || (numeric.length ? "量纲不一致，请在测点档案中核对原始记录" : "当前无数值采样，可在档案中查看状态记录") }}</p>
  </section>
</template>
<style scoped>
.point-history{padding:10px 16px;color:#214855;font-size:12px}
span{color:#48666f;margin-left:12px}
svg{display:block;width:100%;height:clamp(75px,13vh,132px);fill:#355663;font-size:12px}
</style>
