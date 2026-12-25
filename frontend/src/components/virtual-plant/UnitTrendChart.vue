<script setup lang="ts">
import { computed } from "vue";
import { useVirtualPlantStore, type Availability } from "../../stores/virtualPlant";
const store = useVirtualPlantStore();
const width = 760;
const height = 160;
const pad = 24;
function pathFor(values: Array<number | null | undefined>) {
  const valid = values.filter((value): value is number => value !== null && value !== undefined && Number.isFinite(value));
  if (!valid.length) return "";
  const min = Math.min(...valid);
  const max = Math.max(...valid);
  let drawing = false;
  return values.map((value, index) => {
    if (value === null || value === undefined || !Number.isFinite(value)) {
      drawing = false;
      return "";
    }
    const x = pad + (index / Math.max(values.length - 1, 1)) * (width - pad * 2);
    const y = height - pad - ((value - min) / Math.max(max - min, 0.001)) * (height - pad * 2);
    const command = drawing ? "L" : "M";
    drawing = true;
    return `${command}${x.toFixed(1)},${y.toFixed(1)}`;
  }).filter(Boolean).join(" ");
}
const levelPath = computed(() => pathFor(store.history.map((item) => item.level_pct)));
const methanePath = computed(() => pathFor(store.history.map((item) => isUploaded.value && item.methane_quality_code?.trim().toUpperCase()!=="GOOD" ? null : item.methane_mg_l)));
const doPath = computed(() => pathFor(store.history.map((item) => item.do_mg_l)));
const last = computed(() => store.history[store.history.length - 1]);
const isUploaded = computed(() => store.state?.data_mode === "UPLOADED");
function availability(metric: string): Availability {
  return store.selectedUnit?.metric_availability?.[metric] || (isUploaded.value ? "no_record" : "ok");
}
function display(value: number | null | undefined, digits: number, metric: string) {
  if (value !== null && value !== undefined && Number.isFinite(value)) return value.toFixed(digits);
  return availability(metric) === "no_sensor" ? "无测点" : "无记录";
}
const clock = computed(() => {
  if (isUploaded.value && last.value?.timestamp) return new Date(last.value.timestamp).toLocaleString("zh-CN", { hour12: false });
  return `仿真分钟 ${last.value?.simulation_minute ?? 0}`;
});
</script>
<template>
  <div class="vp-trend" data-testid="state-trend">
    <div class="trend-head">
      <strong>{{ store.selectedUnit?.name || "未选择单元" }} · 状态趋势</strong>
      <span data-testid="trend-clock">{{ clock }}</span>
    </div>
    <svg :viewBox="`0 0 ${width} ${height}`" preserveAspectRatio="none">
      <line v-for="n in 4" :key="n" :x1="pad" :x2="width - pad" :y1="pad + ((n - 1) * (height - pad * 2)) / 3" :y2="pad + ((n - 1) * (height - pad * 2)) / 3" />
      <path :d="levelPath" class="trend-level" />
      <path :d="methanePath" class="trend-methane" />
      <path :d="doPath" class="trend-do" />
    </svg>
    <div class="trend-legend">
      <span><i class="level" />液位 {{ display(last?.level_pct, 1, "level_pct") }}<template v-if="last?.level_pct !== null && last?.level_pct !== undefined">%</template></span>
      <span><i class="methane" />水中甲烷 <template v-if="isUploaded && last?.methane_mg_l!=null && last.methane_quality_code?.trim().toUpperCase()!=='GOOD'">待核 · </template>{{ display(last?.methane_mg_l, 2, "methane") }}<template v-if="last?.methane_mg_l !== null && last?.methane_mg_l !== undefined"> mg/L</template></span>
      <span data-testid="trend-do"><i class="do" />DO {{ display(last?.do_mg_l, 2, "DO") }}<template v-if="last?.do_mg_l !== null && last?.do_mg_l !== undefined"> mg/L</template></span>
    </div>
  </div>
</template>
