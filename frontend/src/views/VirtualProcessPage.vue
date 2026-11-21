<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import ProcessTopology from "../components/virtual-plant/ProcessTopology.vue";
import UnitTrendChart from "../components/virtual-plant/UnitTrendChart.vue";
import { useVirtualPlantStore, type Availability } from "../stores/virtualPlant";
const store = useVirtualPlantStore();
const isUploaded = computed(() => store.state?.data_mode === "UPLOADED");
function formatValue(value: number | null | undefined, digits = 0, availability: Availability = "no_record") {
  if (value === null || value === undefined || Number.isNaN(value)) return availability === "no_sensor" ? "无测点" : "无记录";
  return value.toFixed(digits);
}
onMounted(async () => {
  await store.initialize();
  store.startPolling();
});
onUnmounted(() => store.stopPolling());
</script>
<template>
  <section class="vp-process-page">
    <header>
      <div>
        <span class="section-kicker">SAME STATE / 2D VIEW · {{ store.state?.data_mode }}</span>
        <h2>工艺流程与状态传播概览</h2>
      </div>
      <div class="process-actions">
        <button :disabled="store.state?.running" @click="store.start">启动</button>
        <button :disabled="!store.state?.running" @click="store.pause">暂停</button>
        <button :disabled="store.state?.running" @click="store.step(1)">单步</button>
        <button @click="store.reset">重置</button>
      </div>
    </header>
    <div v-if="store.config && store.state" class="process-layout">
      <div class="process-canvas"><ProcessTopology /></div>
      <aside>
        <h3>{{ store.selectedUnit?.name }}</h3>
        <p>{{ store.selectedConfig?.area }} · {{ store.selectedUnit?.status }}</p>
        <dl>
          <dt>{{ isUploaded ? "记录时间" : "仿真分钟" }}</dt>
          <dd>{{ isUploaded && store.state.timestamp ? new Date(store.state.timestamp).toLocaleString("zh-CN", { hour12: false }) : store.state.simulation_minute }}</dd>
          <dt>液位</dt>
          <dd>{{ formatValue(store.selectedUnit?.level_pct, 1, store.selectedUnit?.metric_availability?.level_pct) }}<template v-if="store.selectedUnit?.level_pct !== null && store.selectedUnit?.level_pct !== undefined">%</template></dd>
          <dt>流量</dt>
          <dd>{{ formatValue(store.selectedUnit?.outflow_m3_d, 0, store.selectedUnit?.metric_availability?.outflow_m3_d) }}<template v-if="store.selectedUnit?.outflow_m3_d !== null && store.selectedUnit?.outflow_m3_d !== undefined"> m³/d</template></dd>
          <dt>甲烷风险</dt><dd>{{ store.selectedUnit?.methane_risk }}</dd>
          <dt>数据质量</dt><dd>{{ store.selectedUnit?.data_quality_status }}</dd>
        </dl>
        <p v-if="isUploaded" class="vp-hint">上传数据只读回放；此处不提供示范场景或设备写入。</p>
        <p class="vp-trust-warning">{{ store.selectedConfig?.parameter_source }}</p>
      </aside>
      <UnitTrendChart />
    </div>
  </section>
</template>
