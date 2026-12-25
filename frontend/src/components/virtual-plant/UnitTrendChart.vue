<script setup lang="ts">
import { computed } from "vue";
import { useVirtualPlantStore, type Availability } from "../../stores/virtualPlant";
const store = useVirtualPlantStore();
const width = 760;
const height = 160;
const pad = 24;
const isUploaded = computed(() => store.state?.data_mode === "UPLOADED");
const positions = computed(() => {
  const times = store.history.map(row => isUploaded.value
    ? Date.parse(row.timestamp ?? "") : row.simulation_minute);
  const span = times[times.length - 1] - times[0];
  if (!times.every(Number.isFinite) || !(span > 0)) return times.map(() => width / 2);
  return times.map(time => pad + (time - times[0]) / span * (width - 2 * pad));
});
function pending(code?: string | null) {
  return isUploaded.value && code?.trim().toUpperCase() !== "GOOD";
}
function series(field: "level_pct" | "methane_mg_l" | "do_mg_l",
                quality: "level_quality_code" | "methane_quality_code" | "do_quality_code") {
  return computed(() => {
    const values = store.history.map(row => pending(row[quality]) ? null : row[field]);
    const valid = values.filter((v): v is number => Number.isFinite(v));
    if (!valid.length) return "";
    const min = Math.min(...valid);
    const span = Math.max(...valid) - min;
    let drawing = false;
    return values.map((value, index) => {
      if (value == null || !Number.isFinite(value)) {
        drawing = false;
        return "";
      }
      const y = span ? height - pad - (value - min) / span * (height - pad * 2) : height / 2;
      const xy = positions.value[index].toFixed(1) + "," + y.toFixed(1);
      // A round cap on a zero-length segment makes isolated samples visible.
      const segment = drawing ? "L" + xy : "M" + xy + "h0";
      drawing = true;
      return segment;
    }).filter(Boolean).join(" ");
  });
}
const levelPath = series("level_pct", "level_quality_code");
const methanePath = series("methane_mg_l", "methane_quality_code");
const doPath = series("do_mg_l", "do_quality_code");
const last = computed(() => store.history[store.history.length - 1]);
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
      <strong>{{ store.selectedUnit?.name || "未选择单元" }} · 状态趋势 · 各曲线独立缩放</strong>
      <span data-testid="trend-clock">{{ clock }}</span>
    </div>
    <svg stroke-linecap="round" :viewBox="`0 0 ${width} ${height}`" preserveAspectRatio="none">
      <line v-for="n in 4" :key="n" :x1="pad" :x2="width - pad" :y1="pad + ((n - 1) * (height - pad * 2)) / 3" :y2="pad + ((n - 1) * (height - pad * 2)) / 3" />
      <path :d="levelPath" class="trend-level" />
      <path :d="methanePath" class="trend-methane" />
      <path :d="doPath" class="trend-do" />
    </svg>
    <div class="trend-legend">
      <span><i class="level" />液位 <template v-if="last?.level_pct != null && pending(last.level_quality_code)">待核 · </template>{{ display(last?.level_pct, 1, "level") }}<template v-if="last?.level_pct !== null && last?.level_pct !== undefined">%</template></span>
      <span><i class="methane" />水中甲烷 <template v-if="last?.methane_mg_l != null && pending(last.methane_quality_code)">待核 · </template>{{ display(last?.methane_mg_l, 2, "methane") }}<template v-if="last?.methane_mg_l !== null && last?.methane_mg_l !== undefined"> mg/L</template></span>
      <span data-testid="trend-do"><i class="do" />DO <template v-if="last?.do_mg_l != null && pending(last.do_quality_code)">待核 · </template>{{ display(last?.do_mg_l, 2, "DO") }}<template v-if="last?.do_mg_l !== null && last?.do_mg_l !== undefined"> mg/L</template></span>
    </div>
  </div>
</template>
