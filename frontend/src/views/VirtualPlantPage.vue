<script setup lang="ts">
import { reading, isHeld } from "../components/virtual-plant/reading";
import { defineAsyncComponent, computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import PlantOverview from "../components/virtual-plant/PlantOverview.vue"
import { useRoute, useRouter } from "vue-router";
import PointHistory from "../components/virtual-plant/PointHistory.vue";
import PointBook from "../components/virtual-plant/PointBook.vue";
import GasRate from "../components/virtual-plant/GasRate.vue";
import VirtualPlantScene from "../components/virtual-plant/VirtualPlantScene.vue";
import ProcessTopology from "../components/virtual-plant/ProcessTopology.vue";
import UnitTrendChart from "../components/virtual-plant/UnitTrendChart.vue";
import FormulaRegistry from "../components/virtual-plant/FormulaRegistry.vue";
import { useVirtualPlantStore, type Availability, type EquipmentStatus } from "../stores/virtualPlant";

const router = useRouter();
const store = useVirtualPlantStore();
const route=useRoute()
const simple=computed(()=>route.query.view!=="studio" && store.state?.data_mode==="DEMO" && !store.focusRequest)
async function resumeDemo(){
  await router.replace("/3d?view=studio")
  await store.switchDemo()
}
function openTools(alarms:boolean){
  if(alarms)activeBottom.value="alarms"
  router.push("/3d?view=studio")
}
const BlowerCutaway=defineAsyncComponent(()=>import('../components/virtual-plant/BlowerCutaway.vue'))
const showBlower=ref(false)
const blowerHz=computed(()=>store.selectedUnit?.equipment.find(e=>e.id==='blower_main')?.parameter_value??'—')
const noWaterMethane=computed(()=>store.state?.data_mode==='DEMO' && store.selectedConfig?.initial_methane_mg_l===null)
const canInspectBlower=computed(()=>store.state?.data_mode==='DEMO' && store.selectedUnitId==='blower_house')
watch(canInspectBlower,ok=>{if(!ok)showBlower.value=false})
const inspecting=ref(false)
function nextStop(offset:number){
  const list=store.config?.units
  if(!list?.length)return
  const index=list.findIndex(u=>u.id===store.selectedUnitId)
  store.selectUnit(list[(index+offset+list.length)%list.length].id)
  inspecting.value=true
  scene.value?.inspect()
}
function overview(){
  inspecting.value=false
  scene.value?.resetView()
}
function statusName(code?:string){
  const names:Record<string,string>={illustrative:"示范",running:"运行中",stopped:"停运",maintenance:"检修",fault:"故障"}
  return code && (names[code] || code)
}
const immersive=ref(false)
const expanded=ref(false)
function exitView(e:KeyboardEvent){if(e.key==="Escape"){immersive.value=false;if(inspecting.value) overview()}}
onMounted(()=>window.addEventListener("keydown",exitView))
onUnmounted(()=>window.removeEventListener("keydown",exitView))
const scene = ref<InstanceType<typeof VirtualPlantScene> | null>(null);
const layer = ref<"name" | "methane" | "ch4_concentration">("name");
const gasView=computed(()=>isUploaded.value && layer.value==="ch4_concentration")
const replayReading=computed(()=>{
  const sensors=store.selectedUnit?.sensors.filter(s=>s.metric===(gasView.value?"ch4_concentration":"methane"))||[]
  if(!sensors.length)return "无测点"
  if(sensors.length>1)return sensors.length+" 个测点"
  const s=sensors[0]
  if(s.value==null)return "缺测"
  return [isHeld(s.sampled_at,store.state?.timestamp)?"沿用":"",s.quality_code?.trim().toUpperCase()==="GOOD"?"":"待核",gasView.value || typeof s.value !== "number" ? reading(s.value) : s.value.toFixed(2),s.unit].filter(Boolean).join(" ")
})
const showFormula = ref(false);
const activeBottom = ref<"trend" | "topology" | "alarms" | "point">("trend");
watch(() => store.selectedSensorId, id => {
  if (id && store.state?.replay) activeBottom.value = "point";
  else if (activeBottom.value === "point") activeBottom.value = "trend";
}, {immediate:true});
const equipmentValue = ref(0);
const equipmentStatus = ref<EquipmentStatus>("on");
const equipmentMode = ref<"auto" | "manual">("auto");
const processForm = ref({ status: "running", flow_m3_d: 0, level_pct: 0, methane_mg_l: 0, temperature: 20, pH: 7, energy_kwh: 0, emission_kg_co2eq: 0 });
const processSaved = ref("");
const isUploaded = computed(() => store.state?.data_mode === "UPLOADED");
const plantTotals = computed(() => {
  const units = store.state?.units || [];
  return {
    emission: units.reduce((total, unit) => total + Number(unit.process_values?.emission_kg_co2eq || 0), 0),
    energy: units.reduce((total, unit) => total + Number(unit.process_values?.energy_kwh || 0), 0),
    running: units.filter(unit => unit.status === "running").length,
  };
});
const riskItems = computed(() => [
  { label: "高风险", value: (store.state?.methane_risk_counts?.high || 0) + (store.state?.methane_risk_counts?.critical || 0) },
  { label: "中风险", value: store.state?.methane_risk_counts?.attention || 0 },
  { label: "未分级", value: store.state?.methane_risk_counts?.unknown || 0 },
  { label: "一般／正常", value: store.state?.methane_risk_counts?.normal || 0 },
]);
const simulationClock = computed(() => {
  const minute = store.state?.simulation_minute || 0;
  return `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
});
const actualClock = computed(() => store.state?.timestamp ? new Date(store.state.timestamp).toLocaleString("zh-CN", { hour12: false }) : "");
const alarmCount = computed(() => store.state?.alarms.length || 0);
const activeOnly = ref(false);
watch(() => store.state?.replay?.session_id, () => { activeOnly.value = false; });
const eventLog = computed(() => isUploaded.value && !activeOnly.value
  ? [...(store.state?.events || [])].reverse() : (store.state?.alarms || []));
const statusText: Record<EquipmentStatus, string> = {
  on: "运行", off: "停机", fault: "故障", maintenance: "维护", unknown: "待核",
};
const waterBalanceDelta = computed(() => {
  const input = store.state?.total_inflow_m3_d;
  const output = store.state?.total_outflow_m3_d;
  return input === null || input === undefined || output === null || output === undefined ? null : Math.abs(input - output);
});
const replayProgress = computed(() => {
  const replay = store.state?.replay;
  return replay ? Math.round(replay.index / Math.max(replay.total_timestamps - 1, 1) * 100) : 0;
});
function sampleNote(metric: string) {
  if (!isUploaded.value) return "";
  const points = store.selectedUnit?.sensors.filter(s => s.metric === metric) ?? [];
  if (points.length > 1) return " · 多测点";
  const point = points[0];
  if (point?.value == null) return "";
  const held = isHeld(point.sampled_at, store.state?.timestamp);
  const pending = point.quality_code?.trim().toUpperCase() !== "GOOD";
  return (held ? " · 沿用" : "") + (pending ? " · 待核" : "");
}
const qualityItems = computed(() => {
  const unit = store.selectedUnit;
  const q = unit?.water_quality || {};
  const availability = (metric: string): Availability => unit?.metric_availability?.[metric] || (isUploaded.value ? "no_sensor" : "ok");
  return [
    { label: "COD", metric: "COD", value: q.COD, unit: "mg/L", availability: availability("COD") },
    { label: "氨氮", metric: "NH3N", value: q.NH3N, unit: "mg/L", availability: availability("NH3N") },
    { label: "TN", metric: "TN", value: q.TN, unit: "mg/L", availability: availability("TN") },
    { label: "TP", metric: "TP", value: q.TP, unit: "mg/L", availability: availability("TP") },
    { label: "SS", metric: "SS", value: q.SS, unit: "mg/L", availability: availability("SS") },
    { label: "DO", metric: "DO", value: q.DO, unit: "mg/L", availability: availability("DO") },
    { label: "pH", metric: "pH", value: q.pH, unit: "", availability: availability("pH") },
    { label: "温度", metric: "temperature", value: q.temperature, unit: "°C", availability: availability("temperature") },
  ];
});
function flowDisplay(value: number | null | undefined) {
  return isUploaded.value && value == null ? "无有效值" : formatValue(value);
}
function formatValue(value: number | null | undefined, digits = 0, availability: Availability = "no_record") {
  if (value === null || value === undefined || Number.isNaN(value)) return availability === "no_sensor" ? "无测点" : "无记录";
  return value.toFixed(digits);
}
function seekTimeline(event: Event) {
  void store.seekReplay(Number((event.target as HTMLInputElement).value));
}
function jumpAnomaly() {
  const replay = store.state?.replay;
  if (!replay?.anomaly_timestamps.length) return;
  const current = store.state?.timestamp || "";
  const next = replay.anomaly_timestamps.find(timestamp => timestamp > current) || replay.anomaly_timestamps[0];
  void store.seekReplay(next);
}
watch(() => store.selectedEquipment, (item) => {
  if (item) {
    equipmentValue.value = item.parameter_value ?? 0;
    equipmentStatus.value = item.status;
    equipmentMode.value = item.mode;
  }
}, { immediate: true });
async function applyEquipment() {
  if (isUploaded.value) return;
  await store.updateEquipment({ parameter_value: equipmentValue.value, status: equipmentStatus.value, mode: equipmentMode.value });
}
watch(() => store.selectedUnit, unit => {
  if (!unit) return;
  processForm.value = {
    status: unit.status === "stopped" ? "stopped" : "running",
    flow_m3_d: unit.outflow_m3_d ?? 0,
    level_pct: unit.level_pct ?? 0,
    methane_mg_l: unit.methane_mg_l ?? 0,
    temperature: unit.water_quality?.temperature ?? 20,
    pH: unit.water_quality?.pH ?? 7,
    energy_kwh: Number(unit.process_values?.energy_kwh || 0),
    emission_kg_co2eq: Number(unit.process_values?.emission_kg_co2eq || 0),
  };
  processSaved.value = "";
}, { immediate: true, deep: false });
async function saveProcess() {
  if (isUploaded.value) return;
  try {
    await store.updateProcessUnit({ ...processForm.value, methane_mg_l:noWaterMethane.value?null:processForm.value.methane_mg_l });
    processSaved.value = "参数修改已保存到 DEMO 工艺状态";
  } catch { processSaved.value = "保存失败，请检查参数和 FastAPI 服务"; }
}
onMounted(async () => {
  try { await store.initialize(); store.startPolling(); await nextTick(); }
  catch { /* 页面保留明确的连接错误与重试入口 */ }
});
onUnmounted(() => store.stopPolling());
</script>

<template>
  <section class="vp-page" :class="{ immersive, expanded:expanded || activeBottom!=='trend' }" data-testid="virtual-plant-workbench">
    <div v-if="store.loading" class="vp-loading">
      正在装载水厂配置与{{ isUploaded ? "上传数据回放" : "示范仿真" }}状态…
    </div>
    <PlantOverview v-else-if="store.config && store.state && simple" :clock="simulationClock" @tools="openTools"/>
    <template v-else-if="store.config && store.state">
      <header class="vp-commandbar">
        <div class="vp-command-title">
          <span class="section-kicker">寻清问碳　/　水厂仿真</span>
          <h2>{{ isUploaded ? (store.state.replay?.site || "未分配") + " · 回放示意" : store.config.plant_name }}</h2>
        </div>
      <div class="vp-page-tools">
        <button v-if="!isUploaded" @click="store.focusRequest=0;router.push('/3d')">厂区总览</button>
        <button @click="router.push('/data-ingestion')">数据接入</button>
        <PointBook />
        <button @click="router.push('/process')">查看二维流程</button>
        <button @click="router.push('/process?view=monitor')">运行总览</button>
        <button @click="showFormula = true">查看公式可信度</button>
      </div>
        <div class="vp-live-status">
          <div class="mode-status">
            <small>数据模式</small><b data-testid="current-data-mode">{{ store.state.data_mode }}</b>
          </div>
          <div>
            <small>{{ isUploaded ? "记录时间" : "仿真时间" }}</small>
            <b data-testid="plant-clock">{{ isUploaded ? actualClock : simulationClock }}</b>
          </div>
          <div>
            <small>运行状态</small>
            <b :class="store.state.running ? 'running' : 'paused'">{{ store.state.running ? "运行中" : "已暂停" }}</b>
          </div>
          <div>
            <small>告警</small><b :class="{ danger: alarmCount }">{{ alarmCount }}</b>
          </div>
        </div>
      </header>
      <div class="vp-main-grid">
        <aside class="vp-control-panel">
          <section>
            <div class="vp-panel-title">
              <span>{{ isUploaded ? "离线回放控制" : "场景控制" }}</span>
              <em>{{ isUploaded ? `质量 ${store.state.replay?.quality_grade || "--"}` : statusName(store.scenario?.status) }}</em>
            </div>
            <template v-if="!isUploaded">
              <label class="vp-field">示范场景
                <select :value="store.state.scenario_id" @change="store.loadScenario(($event.target as HTMLSelectElement).value)">
                  <option v-for="item in store.scenarios" :key="item.scenario_id" :value="item.scenario_id">{{ item.name }}</option>
                </select>
              </label>
              <p class="vp-hint">{{ store.scenario?.description }}</p>
            </template>
            <div v-else class="vp-replay-notice">
              <strong>{{ store.state.replay?.site }} · {{ store.state.replay?.progress_saved ? "进度已保存" : "进度未保存" }}</strong>
              <p>上传数据只读回放，不运行示范场景、动力学模型或设备控制。</p>
              <button @click="resumeDemo">切回 DEMO</button>
            </div>
            <div class="vp-control-buttons">
              <button class="primary" :disabled="store.state.running" @click="store.start">启动</button>
              <button :disabled="!store.state.running" @click="store.pause">暂停</button>
              <button :disabled="store.state.running" @click="store.step(1)">单步</button>
              <button @click="store.reset">重置</button>
            </div>
          </section>
          <section>
            <div class="vp-panel-title">
              <span>{{ isUploaded ? "回放速度" : "仿真速度" }}</span><em>{{ store.state.speed }}×</em>
            </div>
            <div class="vp-speed-options">
              <button v-for="speed in [0.25, 1, 5, 15, 60]" :key="speed" :class="{ active: store.state.speed === speed }" @click="store.setSpeed(speed)">{{ speed }}×</button>
            </div>
            <div v-if="isUploaded && store.state.replay" class="vp-timeline vp-replay-timeline">
              <div><span>记录 {{ store.state.replay.index + 1 }} / {{ store.state.replay.total_timestamps }}</span><strong>{{ replayProgress }}%</strong></div>
              <input
                data-testid="replay-timeline"
                type="range"
                min="0"
                :max="(store.state.replay.total_timestamps || 1) - 1"
                :value="store.state.replay.index || 0"
                :aria-label="`回放位置，共 ${store.state.replay.total_timestamps} 条记录`"
                @change="seekTimeline"
              />
              <time>{{ actualClock }}</time>
              <button :disabled="!store.state.replay.anomaly_timestamps.length" @click="jumpAnomaly">跳转异常</button>
              <small>仅按原始时间戳重建记录；缺测保持为空，不自动插值。</small>
            </div>
            <div v-else class="vp-timeline">
              <div><span>00:00</span><strong>{{ simulationClock }}</strong></div>
              <div class="timeline-track"><i :style="{ width: `${Math.min(100, (store.state.simulation_minute % 120) / 1.2)}%` }" /></div>
              <small>统一工艺时间步：1分钟；浏览器帧率不参与工艺计算</small>
            </div>
          </section>
          <section>
            <div class="vp-panel-title"><span>图层与动画</span></div>
            <select v-model="layer" aria-label="三维测点图层" @change="store.showLabels = true">
              <option value="name">工艺名称</option>
              <option value="methane">水中甲烷 · mg/L</option>
              <option value="ch4_concentration">气相甲烷 · %vol</option>
            </select>
            <p v-if="layer !== 'name'" class="vp-hint">{{ isUploaded ? '沿用表示上次采样值，疑值请核查质量码。' : '示范数据，仅水中甲烷可用。' }}浓度不能直接代表排放量。</p>
            <label class="vp-switch"><input v-model="store.showLabels" type="checkbox" /><i />中文标签</label>
            <label class="vp-switch"><input v-model="store.showPipelines" type="checkbox" /><i />水/泥/气管线</label>
            <label class="vp-switch"><input v-model="store.animationEnabled" type="checkbox" /><i />水流与设备动画</label>
            <label class="vp-switch"><input v-model="store.autoCruise" type="checkbox" /><i />自动巡航</label>
          </section>
          <section>
            <div class="vp-panel-title"><span>视图</span></div>
            <div class="vp-view-buttons">
              <button @click="overview">重置视角</button><button @click="inspecting=false;scene?.topView()">顶视图</button><button @click="inspecting=false;scene?.birdView()">鸟瞰图</button>
            </div>
            <p class="vp-hint">左键旋转 · 滚轮缩放 · 右键平移</p>
          </section>
        </aside>
        <main class="vp-stage">
          <div class="camera-dock">
            <button @click="overview">全厂</button>
            <button @click="nextStop(0)">近景巡检</button>
            <template v-if="inspecting">
              <button v-if="['aerobic_tank','mbr_tank'].includes(store.selectedUnitId)" @click="scene?.inspectHeader()">管路特写</button>
              <button v-if="canInspectBlower" @click="showBlower=true">鼓风机剖视</button>
              <button aria-label="上一站" @click="nextStop(-1)">‹</button>
              <button aria-label="下一站" @click="nextStop(1)">›</button>
            </template>
            <button @click="store.showLabels=!store.showLabels">{{store.showLabels?'隐藏标注':'显示标注'}}</button>
            <button @click="immersive=!immersive">{{immersive?'退出沉浸':'沉浸视图'}}</button>
          </div>
          <div v-if="inspecting && store.selectedUnit" class="inspection-readout" aria-live="polite">
            <b>{{store.selectedUnit.name}}</b>　{{statusName(store.selectedUnit.status)}}　·　<template v-if="canInspectBlower">主鼓风机 · 示范频率 {{blowerHz}} Hz</template>
            <template v-else-if="isUploaded">{{gasView?'气相':'水中'}}甲烷 {{replayReading}}</template>
            <template v-else-if="noWaterMethane">未配置水中甲烷</template>
            <template v-else>示范水中甲烷
            {{formatValue(store.selectedUnit.methane_mg_l,2,store.selectedUnit.metric_availability?.methane)}} {{store.selectedUnit.methane_mg_l==null?'':'mg/L'}}</template>
          </div>
          <div class="vp-kpis" :title="isUploaded ? '流量只显示本时刻单一测点的合格读数，原值可在单元详情查看' : undefined">
            <div><small>进水流量</small><strong>{{ flowDisplay(store.state.total_inflow_m3_d) }}</strong><span>m³/d</span></div>
            <div><small>出水流量</small><strong>{{ flowDisplay(store.state.total_outflow_m3_d) }}</strong><span>m³/d</span></div>
            <div><small>进出水流量绝对差</small><strong>{{ flowDisplay(waterBalanceDelta) }}</strong><span>m³/d</span></div>
            <div><small>{{ isUploaded ? "累计记录能耗" : "累计示范能耗" }}</small><strong>{{ formatValue(store.state.total_energy_kwh, 1) }}</strong><span>kWh</span></div>
          </div>
          <BlowerCutaway v-if="showBlower && canInspectBlower" @close="showBlower=false"/>
          <VirtualPlantScene :suspended="showBlower" :key="store.state.replay?.session_id || store.state.data_mode" ref="scene" :layer="layer" />
        </main>
        <aside class="vp-detail-panel">
          <div class="vp-panel-title"><span>对象详情</span><em>{{ statusName(store.selectedUnit?.data_quality_status) }}</em></div>
          <div v-if="store.selectedSensor" class="selected-point" data-testid="selected-point">
            <strong>{{ store.selectedSensor.name }}</strong>
            <span>{{ reading(store.selectedSensor.value, '缺测') }} {{ store.selectedSensor.unit }} · {{ isHeld(store.selectedSensor.sampled_at, store.state.timestamp) ? '沿用 · ' : '' }}{{ store.selectedSensor.quality_code || store.selectedSensor.quality_status }}</span>
            <small v-if="store.selectedSensor.sampled_at">{{ new Date(store.selectedSensor.sampled_at).toLocaleString("zh-CN") }} · 源行 {{ store.selectedSensor.source_row }}</small>
            <button @click="scene?.focusUnit()">重新定位</button>
          </div>
          <template v-if="store.selectedUnit && store.selectedConfig">
            <div class="vp-object-heading">
              <div>
                <span v-if="!gasView" :class="`risk-dot risk-${store.selectedUnit.methane_risk}`" />
                <div><h3>{{ store.selectedUnit.name }}</h3><p>{{ store.selectedConfig.area }}</p></div>
              </div>
              <span :class="`unit-status ${store.selectedUnit.status}`">{{ statusName(store.selectedUnit.status) }}</span>
            </div>
            <div class="vp-detail-stats">
              <div><small>液位{{ sampleNote('level') }}</small><strong>{{ formatValue(store.selectedUnit.level_pct, 1, store.selectedUnit.metric_availability?.level) }}<template v-if="store.selectedUnit.level_pct !== null">%</template></strong></div>
              <div><small>有效容积</small><strong>{{ store.selectedConfig.effective_volume_m3 }} m³</strong></div>
              <div><small>出流{{ sampleNote('flow') }}</small><strong>{{ formatValue(store.selectedUnit.outflow_m3_d, 0, store.selectedUnit.metric_availability?.flow) }}<template v-if="store.selectedUnit.outflow_m3_d !== null"> m³/d</template></strong></div>
              <div v-if="canInspectBlower"><small>示范频率</small><strong>{{blowerHz}} Hz</strong></div>
              <div v-else-if="isUploaded" :data-testid="gasView?'gas-stat':'water-stat'"><small>{{gasView?'气相':'水中'}}甲烷记录值</small><strong>{{replayReading}}</strong></div>
              <div v-else-if="noWaterMethane"><small>水中甲烷</small><strong>未配置</strong></div>
              <div v-else><small>水中甲烷示范值</small><strong>{{ formatValue(store.selectedUnit.methane_mg_l, 2, store.selectedUnit.metric_availability?.methane) }}<template v-if="store.selectedUnit.methane_mg_l !== null"> mg/L</template></strong></div>
            </div>
            <section v-if="isUploaded" class="vp-detail-section">
              <h4>甲烷采样记录 · 只读</h4>
              <p v-for="sensor in store.selectedUnit.sensors.filter(s => ['methane','ch4_concentration'].includes(s.metric))" :key="sensor.id">
                <button type="button" @click="store.selectSensor(store.selectedUnit!.unit_id,sensor.id);activeBottom='point'">{{sensor.metric==='methane'?'水中':'气相'}} · {{sensor.name}} ↗</button>
                {{ isHeld(sensor.sampled_at,store.state.timestamp)?'沿用 · ':'' }}{{ reading(sensor.value, '缺测') }} {{ sensor.unit }} · {{ sensor.quality_code }}
                <br>{{ sensor.sampled_at ? new Date(sensor.sampled_at).toLocaleString('zh-CN') : '尚无记录' }}
              </p>
              <small>未核定排放量，缺测不计为零。</small>
              <GasRate v-if="store.state.replay && store.state.timestamp"
                :key="[store.state.replay.session_id,store.state.timestamp,store.selectedUnit.unit_id,store.state.running].join('|')"
                :session="store.state.replay.session_id" :timestamp="store.state.timestamp"
                :unit="store.selectedUnit" :running="store.state.running" />
            </section>
            <section v-else class="vp-plant-summary">
              <div><span>全厂示范排放</span><b>{{ plantTotals.emission.toFixed(1) }} kg CO₂e</b></div>
              <div><span>登记能耗</span><b>{{ plantTotals.energy.toFixed(1) }} kWh</b></div>
              <div><span>运行单元</span><b>{{ plantTotals.running }} / {{ store.state.units.length }}</b></div>
              <div class="vp-risk-counts"><span v-for="item in riskItems" :key="item.label">{{ item.label }} <b>{{ item.value }}</b></span></div>
            </section>
            <section v-if="!isUploaded" class="vp-detail-section vp-process-editor">
              <h4>{{ isUploaded ? '工艺区参数（只读）' : '工艺区参数编辑' }}</h4>
              <div class="vp-process-fields">
                <label>运行状态<select v-model="processForm.status" :disabled="isUploaded"><option value="running">运行</option><option value="stopped">停止</option></select></label>
                <label v-if="!noWaterMethane">水中甲烷（mg/L）<input v-model.number="processForm.methane_mg_l" type="number" min="0" step="0.01" :disabled="isUploaded" /></label>
                <label>流量（m³/d）<input v-model.number="processForm.flow_m3_d" type="number" min="0" :disabled="isUploaded" /></label>
                <label>液位（%）<input v-model.number="processForm.level_pct" type="number" min="0" max="100" :disabled="isUploaded" /></label>
                <label>温度（°C）<input v-model.number="processForm.temperature" type="number" :disabled="isUploaded" /></label>
                <label>pH<input v-model.number="processForm.pH" type="number" min="0" max="14" step="0.1" :disabled="isUploaded" /></label>
                <label>登记能耗（kWh）<input v-model.number="processForm.energy_kwh" type="number" min="0" :disabled="isUploaded" /></label>
                <label>示范排放（kg CO₂e）<input v-model.number="processForm.emission_kg_co2eq" type="number" min="0" :disabled="isUploaded" /></label>
              </div>
              <button v-if="!isUploaded" class="primary full" :disabled="store.actionPending" @click="saveProcess">保存参数修改</button>
              <p v-if="processSaved" class="vp-save-status" aria-live="polite">{{ processSaved }}</p>
            </section>
            <section class="vp-detail-section">
              <h4>当前测点</h4>
              <div class="vp-quality-grid">
                <div v-for="item in qualityItems" :key="item.metric" :data-testid="`quality-${item.metric}`" :class="`availability-${item.availability}`">
                  <span>{{ item.label }}{{ sampleNote(item.metric) }}</span><b>{{ formatValue(item.value, 2, item.availability) }}</b><small>{{ item.unit }}</small>
                </div>
              </div>
              <button v-for="sensor in store.selectedUnit.sensors" :key="sensor.id" class="vp-sensor-row" :class="{ selected: store.selectedSensorId === sensor.id }" @click="store.selectSensor(store.selectedUnit!.unit_id, sensor.id)">
                <span>{{ sensor.name }}</span>
                <b>{{ reading(sensor.value, sensor.availability === 'no_sensor' ? '无测点' : '无记录') }} {{ sensor.value === null ? "" : sensor.unit }}</b>
                <em>{{ sensor.quality_status }}</em>
              </button>
            </section>
            <section class="vp-detail-section">
              <h4>{{ isUploaded ? "设备记录（只读）" : "可调设备" }}</h4>
              <div v-if="!store.selectedUnit.equipment.length" class="vp-empty">该单元未配置设备</div>
              <button v-for="equipment in store.selectedUnit.equipment" :key="equipment.id" class="vp-equipment-row" :class="[{ selected: store.selectedEquipmentId === equipment.id }, `status-${equipment.status}`]" @click="store.selectEquipment(store.selectedUnit!.unit_id, equipment.id)">
                <span><i />{{ equipment.name }}</span>
                <b v-if="isUploaded" :title="equipment.status_sampled_at ? new Date(equipment.status_sampled_at).toLocaleString('zh-CN') : '无状态记录'">
                  {{ isHeld(equipment.status_sampled_at,store.state.timestamp) ? '沿用 · ' : '' }}{{ equipment.status_sampled_at ? statusText[equipment.status] : '无状态记录' }}
                  <template v-if="equipment.parameter_value != null"> · {{ equipment.parameter_value }}{{ equipment.parameter_unit }}</template>
                </b>
                <b v-else>{{ equipment.status }} · {{ equipment.parameter_value ?? "无记录" }}{{ equipment.parameter_value === null ? "" : equipment.parameter_unit }}</b>
              </button>
              <div v-if="!isUploaded && store.selectedEquipment && store.selectedEquipmentConfig" class="vp-equipment-editor">
                <div class="editor-row">
                  <label>状态<select v-model="equipmentStatus"><option value="on">开启</option><option value="off">停止</option><option value="fault">故障</option><option value="maintenance">维护</option></select></label>
                  <label>模式<select v-model="equipmentMode"><option value="auto">自动</option><option value="manual">手动</option></select></label>
                </div>
                <label class="vp-field">{{ store.selectedEquipmentConfig.adjustable_parameter }}<output>{{ equipmentValue }}{{ store.selectedEquipmentConfig.parameter_unit }}</output>
                  <input v-model.number="equipmentValue" type="range" :min="store.selectedEquipmentConfig.parameter_min" :max="store.selectedEquipmentConfig.parameter_max" step="1" />
                </label>
                <p class="vp-trust-warning">示范关系：{{ store.selectedEquipmentConfig.relationship_status }}，待具体设备性能曲线校准</p>
                <button class="primary full" @click="applyEquipment">应用设备调整</button>
              </div>
              <p v-else-if="isUploaded && store.selectedEquipment" class="vp-hint">UPLOADED 模式禁止设备写入，仅显示上传记录。</p>
            </section>
            <section class="vp-source-card"><span>参数来源</span><p>{{ store.selectedConfig.parameter_source }}</p><b>{{ store.state.disclaimer }}</b></section>
          </template>
        </aside>
      </div>
      <section class="vp-bottom-panel">
        <nav>
          <button v-if="store.selectedSensor && isUploaded" :class="{ active: activeBottom === 'point' }" @click="activeBottom = 'point'">测点采样</button>
          <button :class="{ active: activeBottom === 'trend' }" @click="activeBottom = 'trend'; expanded=true">状态趋势</button>
          <button :class="{ active: activeBottom === 'topology' }" @click="activeBottom = 'topology'">2D工艺拓扑</button>
          <button :class="{ active: activeBottom === 'alarms' }" @click="activeBottom = 'alarms'">告警与事件 <span>{{ alarmCount }}</span></button>
          <button v-if="activeBottom==='trend'" style="margin-left:auto" @click="expanded=!expanded">{{expanded?'收起趋势':'展开趋势'}}</button>
        </nav>
        <PointHistory v-if="activeBottom === 'point' && store.selectedSensor && isUploaded" />
        <UnitTrendChart v-else-if="activeBottom === 'trend'" />
        <ProcessTopology v-else-if="activeBottom === 'topology'" />
        <div v-else class="vp-alarm-log">
          <div v-if="isUploaded" class="vp-event-filter" role="group" aria-label="回放事件筛选">
            <button :aria-pressed="!activeOnly" @click="activeOnly=false">最近事件 · {{ store.state.events.length }}</button>
            <button :aria-pressed="activeOnly" @click="activeOnly=true">当前告警 · {{ alarmCount }}</button>
          </div>
          <div v-if="!eventLog.length" class="vp-empty good">{{ activeOnly ? "当前无活动告警" : "暂无告警或事件" }}</div>
          <article v-for="(alarm, i) in eventLog" :key="alarm.id + i" :class="alarm.severity">
            <time>{{ alarm.timestamp ? new Date(alarm.timestamp).toLocaleString("zh-CN", { hour12: false }) : `T+${alarm.simulation_minute} min` }}</time>
            <strong>{{ alarm.message }}</strong>
            <button v-if="alarm.unit_id" @click="store.locate(alarm.unit_id)">定位单元</button><button v-if="alarm.unit_id" @click="store.locate(alarm.unit_id);router.push('/process?view=monitor')">追踪流程</button><p>处理说明：{{ alarm.recoverable_action }}</p>
          </article>
        </div>
      </section>
      <p v-if="store.error" class="vp-error">{{ store.error }}</p>
    </template>
    <div v-else class="vp-fatal-error" role="alert"><strong>水厂仿真暂时无法加载</strong><p>{{ store.error || '场景配置不可用，请重试。' }}</p><button @click="store.initialize(true)">重新连接并加载</button><button @click="router.push('/data-ingestion')">检查数据接入</button></div>
    <FormulaRegistry v-if="showFormula" @close="showFormula = false" />
  </section>
</template>

