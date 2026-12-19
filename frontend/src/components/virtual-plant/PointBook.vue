<script setup lang="ts">
import { reading } from "./reading";
import { computed, ref, watch } from "vue";
import { useVirtualPlantStore } from "../../stores/virtualPlant";
import { api } from "../../api";

const store = useVirtualPlantStore();
const modal = ref<HTMLDialogElement>();
const open = ref(false);
const query = ref("");
const filter = ref("");
const unitId = ref("");
const chosen = ref("");
const points = computed(() => (store.state?.units || []).flatMap(unit =>
  unit.sensors.map(sensor => {
    const bad = ["BAD","INVALID","FAULT"].includes(sensor.quality_code?.trim().toUpperCase() || "");
    const held = sensor.sampled_at && store.state?.timestamp &&
      Date.parse(sensor.sampled_at) < Date.parse(store.state.timestamp);
    const status = bad ? "疑值" : sensor.value == null ? "缺测" : held ? "沿用" : store.state?.replay ? "本帧" : "示范";
    return { unit, sensor, status };
  })));
const rows = computed(() => points.value.filter(({unit,sensor,status}) =>
  (!unitId.value || unitId.value === unit.unit_id) &&
  (!filter.value || filter.value === status) &&
  [unit.name,sensor.name,sensor.equipment_id,sensor.location,sensor.source_tag,sensor.metric,sensor.id]
    .join(" ").toLowerCase().includes(query.value.toLowerCase())));
const current = computed(() => rows.value.find(row => row.sensor.id === chosen.value) || rows.value[0]);
type Sample = {
  source_row: number; timestamp: string; quality_code: string; value: number | null;
  status_value: string | null; unit: string | null; original_value: unknown; source_unit: string | null;
};
const trace = ref<{records: Sample[]; sample_count: number} | null>(null);
const message = ref("");
function time(value?: string | null) {
  return value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "尚未采样";
}
function show() {
  filter.value = ""; query.value = ""; unitId.value = "";
  chosen.value = store.selectedSensorId || store.selectedUnit?.sensors[0]?.id || "";
  open.value = true;
  modal.value?.showModal();
}
function locate() {
  if (!current.value) return;
  store.locate(current.value.unit.unit_id, current.value.sensor.id);
  modal.value?.close();
}
watch([open, () => current.value?.sensor.id, () => store.state?.replay?.session_id,
  () => store.state?.replay?.index], async (_, __, cleanup) => {
  trace.value = null;
  message.value = "";
  const replay = store.state?.replay;
  const id = current.value?.sensor.id;
  if (!open.value || !replay || !id) return;
  const request = new AbortController();
  cleanup(() => request.abort());
  message.value = "正在读取原始采样…";
  try {
    const {data} = await api.get("/virtual-plant/ingestion/replay/points/" + encodeURIComponent(id),
      { params: { session_id: replay.session_id, limit: 120 }, signal: request.signal });
    if (request.signal.aborted) return;
    if (Date.parse(data.as_of) !== Date.parse(store.state?.timestamp || "")) {
      message.value = "回放时刻已变化，请暂停后核对";
      return;
    }
    trace.value = data;
    message.value = "";
  } catch {
    if (!request.signal.aborted) message.value = "无法读取记录，请检查回放会话";
  }
});
</script>

<template>
  <button type="button" @click="show">测点档案</button>
  <Teleport to="body">
    <dialog ref="modal" class="point-book" aria-label="测点档案" @close="open=false">
      <header><div><small>{{ store.state?.replay?.site || "示范仿真" }} · {{ store.state?.replay ? time(store.state.timestamp) : "模拟读数" }}</small>
        <h2>测点档案 <span>{{ rows.length }} / {{ points.length }}</span></h2></div>
        <button @click="modal?.close()">关闭档案</button></header>
      <div class="search">
        <input v-model.trim="query" type="search" aria-label="搜索测点" placeholder="查找单元、仪表编号或测点位置" />
        <select v-model="unitId" aria-label="按工艺单元筛选"><option value="">全部工艺单元</option>
          <option v-for="u in store.state?.units" :key="u.unit_id" :value="u.unit_id">{{ u.name }}</option>
        </select>
        <select v-model="filter" aria-label="按读数状态筛选"><option value="">全部状态</option>
          <option v-for="status in (store.state?.replay ? ['本帧','沿用','疑值','缺测'] : ['示范','缺测'])" :key="status">{{ status }}</option>
        </select>
      </div>
      <div v-if="current" class="split">
        <div class="point-list">
          <button v-for="item in rows" :key="item.sensor.id" :aria-pressed="current.sensor.id === item.sensor.id" @click="chosen=item.sensor.id">
            <small>{{ item.unit.name }} · {{ item.status }}</small>
            <strong>{{ item.sensor.name }}</strong>
            <span>{{ reading(item.sensor.value, '—') }} {{ item.sensor.unit }}</span>
          </button>
        </div>
        <section class="detail">
          <small>{{ current.unit.name }} / {{ current.sensor.metric }}</small>
          <h3>{{ current.sensor.name }}</h3>
          <div class="reading"><b>{{ reading(current.sensor.value, '—') }} {{ current.sensor.unit }}</b>
            <span>{{ current.status }} · {{ current.sensor.quality_code || current.sensor.quality_status }}</span></div>
          <p v-if="store.state?.replay">最近采样 {{ time(current.sensor.sampled_at) }} · 源行 {{ current.sensor.source_row ?? '—' }}</p>
          <button class="locate" @click="locate">定位到工艺单元</button>
          <p>位置按工艺单元示意，标记不代表仪表现场坐标。</p>
          <p v-if="message" role="status">{{ message }}</p>
          <template v-if="trace">
            <h4>原始采样 · 共 {{ trace.sample_count }} 条</h4>
            <small>截至回放时刻，最近 120 条。沿用值不重复计数。</small>
            <div class="table-scroll"><table><thead><tr><th>时间 / 源行</th><th>原值</th><th>标准值</th><th>质量码</th></tr></thead>
              <tbody><tr v-for="(row,index) in trace.records.slice().reverse()" :key="index">
                <td>{{ time(row.timestamp) }}<br>第 {{ row.source_row }} 行</td>
                <td>{{ row.original_value ?? '—' }} {{ row.source_unit }}</td>
                <td>{{ reading(row.value ?? row.status_value) }} {{ row.unit }}</td>
                <td>{{ row.quality_code }}</td>
              </tr></tbody>
            </table></div>
          </template>
        </section>
      </div>
      <p v-else>没有匹配的测点，请调整筛选条件。</p>
    </dialog>
  </Teleport>
</template>

<style scoped>
.point-book{margin:auto;width:min(940px,94vw);max-height:90vh;overflow:auto;border:1px solid #bed4dc;border-radius:16px;background:#f6fafb;color:#173a46;padding:22px;box-shadow:0 20px 60px #08293744;font-size:14px}
.point-book::backdrop{background:#09283575}
header,.reading,.search{display:flex;justify-content:space-between;gap:10px;align-items:center;flex-wrap:wrap}
h2,h3,h4,p{margin:6px 0 12px}
small,p,h2 span{font-size:12px;color:#496772;line-height:1.65}
input,button,select{border:1px solid #bfd5dc;color:#163844;border-radius:7px;background:white;font:inherit;padding:9px 12px}
button{cursor:pointer}
input{flex:1;min-width:180px}
.split{display:grid;grid-template-columns:minmax(205px,32%) minmax(0,1fr);gap:14px;margin-top:16px}
.point-list,.detail{max-height:56vh;overflow:auto;overflow-wrap:anywhere}
.point-list button{width:100%;text-align:left;display:grid;gap:3px;margin-bottom:5px}
.point-list button[aria-pressed=true]{border-color:#007c72;background:#e4f7f4;box-shadow:inset 4px 0 #007c72}
.detail{background:white;padding:17px;border:1px solid #d8e6eb;border-radius:10px}
.reading b{font-size:22px;color:#006a61}
.locate{background:#006a61;color:white}
.table-scroll{overflow:auto}
table{width:100%;text-align:left;border-collapse:collapse;font-size:12px}
td,th{padding:8px 5px;border-bottom:1px solid #e0ebed}
@media(max-width:700px){.split{grid-template-columns:1fr}.point-list{max-height:22vh}}
</style>
