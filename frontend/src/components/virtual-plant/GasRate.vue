<script setup lang="ts">
import { reading } from "./reading";
import { computed, ref, watch } from "vue";
import { api } from "../../api";
import type { UnitState } from "../../stores/virtualPlant";

const props = defineProps<{ session: string; timestamp: string; unit: UnitState; running: boolean }>();
const outlets = computed(() => [...new Set(props.unit.sensors
  .filter(s => s.metric === "ch4_concentration")
  .map(s => s.location || ""))]);
const outlet = ref(outlets.value[0] || "");
const confirmed = ref(false);
const pending = ref(false);
const failure = ref("");
type Estimate = {
  issues: string[];
  kg_ch4_h: number | null;
  formula: string;
  scope: string;
  sources: {source_row: number; source_tag: string; standard_tag: string; value: number; unit: string}[];
};
const result = ref<Estimate | null>(null);
watch(outlet, () => { confirmed.value = false; result.value = null; failure.value = ""; });
async function inspect() {
  pending.value = true;
  failure.value = "";
  try {
    result.value = (await api.post<Estimate>("/virtual-plant/ingestion/replay/gas-rate", {
      session_id: props.session, timestamp: props.timestamp, unit_id: props.unit.unit_id,
      location: outlet.value, confirmed_dry_absolute: confirmed.value,
    })).data;
  } catch {
    result.value = null;
    failure.value = "无法核对，请刷新回放会话";
  } finally { pending.value = false; }
}
</script>

<template>
  <div class="gas-check">
    <h4>单出口 · 甲烷流率</h4>
    <small v-if="!outlets.length">缺少气相甲烷测点。水中浓度不能代替气相浓度。</small>
    <small v-else-if="running">暂停回放以核对当前时刻的采样记录。</small>
    <template v-else>
      <select v-model="outlet" aria-label="气体出口" :disabled="pending">
        <option v-for="id in outlets" :key="id" :value="id">{{ id || "缺少出口标识" }}</option>
      </select>
      <small v-if="!outlet">请在长表的「测点位置」列填写同一出口编号。</small>
      <template v-else>
        <button :disabled="pending" @click="inspect">核对同步数据</button>
        <p v-if="failure" role="alert">{{ failure }}</p>
        <template v-if="result">
          <small v-for="row in result.sources" :key="row.source_row + row.standard_tag">
            第 {{ row.source_row }} 行 · {{ row.source_tag || row.standard_tag }} · {{ reading(row.value, "缺测") }} {{ row.unit }}
          </small>
          <small v-for="issue in result.issues" :key="issue">{{ issue }}</small>
          <template v-if="!result.issues.length">
            <label><input v-model="confirmed" :disabled="pending" type="checkbox" />
              已核实同一密闭出口、干基浓度、干气工况流量与绝对压力，适用理想气体近似
            </label>
            <button :disabled="pending || !confirmed" @click="inspect">试算甲烷流率</button>
            <output v-if="confirmed && result.kg_ch4_h !== null">
              {{ Number(result.kg_ch4_h.toPrecision(5)) }} kg CH₄/h
              <small>{{ result.scope }} · {{ result.formula }}</small>
            </output>
          </template>
        </template>
      </template>
    </template>
  </div>
</template>

<style scoped>
.gas-check { display:grid; gap:8px; margin-top:12px; font-size:12px; line-height:1.55; overflow-wrap:anywhere; }
.gas-check output { font-size:17px; font-weight:650; font-variant-numeric:tabular-nums; }
.gas-check small { display:block; font-size:11px; font-weight:400; }
.gas-check select { min-width:0; width:100%; }
</style>
