<script setup lang="ts">
import { reading, isHeld } from "./reading";
import { computed, onMounted, ref, watch } from "vue";
import { useVirtualPlantStore } from "../../stores/virtualPlant";

type EditorNode = { id: string; name: string; type: string; x: number; y: number; original: boolean };
type EditorPipe = { id: string; source: string; target: string; medium: string; label: string };
type EditorZone = { id: string; name: string; color: string; x: number; y: number; width: number; height: number };
const store = useVirtualPlantStore();
const nodes = ref<EditorNode[]>([]);
const pipes = ref<EditorPipe[]>([]);
const zones = ref<EditorZone[]>([]);
const selectedNodeId = ref("");
const selectedPipeId = ref("");
const selectedZoneId = ref("");
const newName = ref("新工艺组件");
const newType = ref("预处理");
const description = ref("");
const pipeMedium = ref("水流");
const pipeLabel = ref("主流程");
const pipeSource = ref("");
const pipeTarget = ref("");
const zoneName = ref("新工艺分区");
const zoneColor = ref("#2c7280");
const status = ref("");
const busy = ref(false);
const loaded = ref(false);
const form = ref<Record<string, any>>({ status: "running", flow_m3_d: 0, energy_kwh: 0, TN_in: 0, TN_out: 0, COD_in: 0, COD_out: 0, PAC: 0, PAM: 0, description: "", notes: "" });
const isUploaded = computed(() => store.state?.data_mode === "UPLOADED");
const selectedNode = computed(() => nodes.value.find(node => node.id === selectedNodeId.value));
const selectedZone = computed(() => zones.value.find(zone => zone.id === selectedZoneId.value));
const selectedUnit = computed(() => store.state?.units.find(unit => unit.unit_id === selectedNodeId.value));
const selectedConfig = computed(() => store.config?.units.find(unit => unit.id === selectedNodeId.value));
const isBio = computed(() => ["anaerobic", "anoxic", "aerobic"].some(type => selectedConfig.value?.process_type.toLowerCase().includes(type)) || /厌氧|缺氧|好氧/.test(selectedUnit.value?.name || ""));
const isDF = computed(() => /DF/i.test(selectedUnit.value?.name || ""));
const isSludge = computed(() => /污泥/.test(selectedUnit.value?.name || ""));
const originalNodes = computed<EditorNode[]>(() => (store.config?.units || []).map((unit, index) => ({ id: unit.id, name: unit.name, type: unit.area, original: true, x: 110 + (index % 4) * 250, y: 90 + Math.floor(index / 4) * 145 })));
const originalPipes = computed<EditorPipe[]>(() => (store.config?.connections || []).map((pipe, index) => ({ id: `original-${index}`, source: pipe.source_unit_id, target: pipe.target_unit_id, medium: pipe.medium === "water" ? "水流" : pipe.medium === "sludge" ? "污泥" : "空气", label: "" })));
const defaultZones = (): EditorZone[] => [
  { id: "zone-pre", name: "预处理区", color: "#4b9fd1", x: 25, y: 20, width: 470, height: 135 },
  { id: "zone-bio", name: "生物与深度处理区", color: "#58ad7d", x: 515, y: 20, width: 460, height: 280 },
  { id: "zone-sludge", name: "污泥与辅助区", color: "#c28a54", x: 25, y: 315, width: 950, height: 250 },
];
const legacyZoneColors: Record<string, string> = { "zone-pre": "#285f73", "zone-bio": "#286c61", "zone-sludge": "#725b3c" };
function nodePalette(node: EditorNode) {
  const text = `${node.type} ${node.name}`;
  if (/厌氧/.test(text)) return { fill: "#443657", stroke: "#a68ad2", accent: "#c6a9ed" };
  if (/缺氧/.test(text)) return { fill: "#55482d", stroke: "#c5a455", accent: "#e4c776" };
  if (/好氧/.test(text)) return { fill: "#254c3b", stroke: "#5bb97c", accent: "#82d99a" };
  if (/预处理/.test(text)) return { fill: "#234861", stroke: "#4b9fd1", accent: "#75c4e9" };
  if (/深度处理/.test(text)) return { fill: "#40365e", stroke: "#9982d5", accent: "#b9a5e9" };
  if (/污泥处理/.test(text)) return { fill: "#573e2d", stroke: "#c28a54", accent: "#e1ae76" };
  if (/能源设备|辅助设施/.test(text)) return { fill: "#543641", stroke: "#c77b91", accent: "#e5a0b1" };
  if (/出水/.test(text)) return { fill: "#194c50", stroke: "#48b6b1", accent: "#73d6ce" };
  if (/生物处理/.test(text)) return { fill: "#2d4b38", stroke: "#70af7c", accent: "#9acd9f" };
  return { fill: "#2b414e", stroke: "#6d8fa2", accent: "#9db8c6" };
}
function nodeStyle(node: EditorNode) {
  const palette = nodePalette(node);
  return { "--node-fill": palette.fill, "--node-stroke": palette.stroke, "--node-accent": palette.accent };
}
function restore(showMessage = true) {
  nodes.value = originalNodes.value.map(node => ({ ...node }));
  pipes.value = originalPipes.value.map(pipe => ({ ...pipe }));
  zones.value = defaultZones();
  selectedNodeId.value = store.selectedUnitId || nodes.value[0]?.id || "";
  selectedPipeId.value = ""; selectedZoneId.value = "";
  if (showMessage) status.value = "已恢复原始工艺流程（不会影响后端工艺参数）";
}
function persist() { if (loaded.value) localStorage.setItem("virtual-plant-process-editor-v1", JSON.stringify({ nodes: nodes.value, pipes: pipes.value, zones: zones.value, descriptions: Object.fromEntries(nodes.value.map(node => [node.id, node.type])) })); }
function loadLayout() {
  const saved = localStorage.getItem("virtual-plant-process-editor-v1");
  if (!saved) { restore(false); loaded.value = true; return; }
  try {
    const parsed = JSON.parse(saved);
    const originals = new Map(originalNodes.value.map(node => [node.id, node]));
    nodes.value = (parsed.nodes || []).map((node: EditorNode) => ({ ...node, name: originals.get(node.id)?.name || node.name, original: originals.has(node.id) }));
    for (const node of originalNodes.value) if (!nodes.value.some(item => item.id === node.id)) nodes.value.push({ ...node });
    pipes.value = parsed.pipes || [];
    const defaults = defaultZones();
    zones.value = (parsed.zones || []).map((zone: EditorZone) => {
      const replacement = defaults.find(item => item.id === zone.id);
      return replacement && legacyZoneColors[zone.id] === zone.color ? { ...zone, color: replacement.color } : zone;
    });
    selectedNodeId.value = store.selectedUnitId || nodes.value[0]?.id || "";
    loaded.value = true;
  } catch { restore(false); loaded.value = true; }
}
function selectNode(id: string) { selectedNodeId.value = id; selectedPipeId.value = ""; selectedZoneId.value = ""; if (store.state?.units.some(unit => unit.unit_id === id)) void store.selectUnit(id); }
function addComponent() {
  const name = newName.value.trim(); if (!name) { status.value = "请输入组件名称"; return; }
  if (nodes.value.some(node => node.name === name)) { status.value = "组件名称已存在"; return; }
  const id = `custom-${Date.now()}`;
  nodes.value.push({ id, name, type: newType.value, original: false, x: 110 + (nodes.value.length % 4) * 250, y: 90 + (Math.floor(nodes.value.length / 4) % 4) * 145 });
  selectedNodeId.value = id; status.value = `已添加自定义组件“${name}”，布局保存在当前浏览器`;
}
function updateDescription() { if (selectedNode.value) { selectedNode.value.type = description.value.trim() || selectedNode.value.type; status.value = "组件说明已更新"; } }
function connect() {
  if (!pipeSource.value || !pipeTarget.value || pipeSource.value === pipeTarget.value) { status.value = "请选择两个不同的组件"; return; }
  pipes.value.push({ id: `pipe-${Date.now()}`, source: pipeSource.value, target: pipeTarget.value, medium: pipeMedium.value, label: pipeLabel.value.trim() });
  status.value = "管线已连接";
}
function removeSelected() {
  if (selectedPipeId.value) pipes.value = pipes.value.filter(pipe => pipe.id !== selectedPipeId.value);
  else if (selectedZoneId.value) zones.value = zones.value.filter(zone => zone.id !== selectedZoneId.value);
  else if (selectedNodeId.value) {
    if (selectedNode.value?.original) { status.value = "原始工艺单元不能从统一状态中删除；可删除其新增管线或清空自定义画布"; return; }
    nodes.value = nodes.value.filter(node => node.id !== selectedNodeId.value); pipes.value = pipes.value.filter(pipe => pipe.source !== selectedNodeId.value && pipe.target !== selectedNodeId.value);
  }
  selectedNodeId.value = ""; selectedPipeId.value = ""; selectedZoneId.value = ""; status.value = "所选画布元素已删除";
}
function clearCanvas() { if (!window.confirm("确定清空自定义画布吗？可点击“恢复原始流程”还原。")) return; nodes.value = []; pipes.value = []; selectedNodeId.value = ""; status.value = "画布已清空，后端统一工艺状态未改变"; }
function addZone() { if (!zoneName.value.trim()) return; zones.value.push({ id: `zone-${Date.now()}`, name: zoneName.value.trim(), color: zoneColor.value, x: 45 + zones.value.length * 20, y: 45 + zones.value.length * 20, width: 330, height: 170 }); status.value = "分区已添加"; }
function renameZone() { if (selectedZone.value) { selectedZone.value.name = zoneName.value.trim() || selectedZone.value.name; selectedZone.value.color = zoneColor.value; status.value = "分区名称与颜色已更新"; } }
function pipePath(pipe: EditorPipe) { const source = nodes.value.find(node => node.id === pipe.source); const target = nodes.value.find(node => node.id === pipe.target); if (!source || !target) return ""; return `M ${source.x} ${source.y} L ${target.x} ${target.y}`; }
function pipeLabelPosition(pipe: EditorPipe) { const source = nodes.value.find(node => node.id === pipe.source); const target = nodes.value.find(node => node.id === pipe.target); return source && target ? { x: (source.x + target.x) / 2, y: (source.y + target.y) / 2 - 7 } : { x: 0, y: 0 }; }
function pipeColor(medium: string) { return medium === "水流" ? "#46a9cf" : medium === "污泥" ? "#aa8257" : medium === "臭气" ? "#9b83b2" : "#63d0bd"; }
watch(() => store.focusRequest, count => {
  if (!count) return;
  selectedPipeId.value = ""; selectedZoneId.value = "";
  selectedNodeId.value = store.selectedUnitId;
});
watch(selectedUnit, unit => {
  if (!unit || isUploaded.value) return;
  const values = unit.process_values || {};
  form.value = { status: unit.status === "stopped" ? "stopped" : "running", flow_m3_d: unit.outflow_m3_d ?? 0, energy_kwh: Number(values.energy_kwh || 0), TN_in: Number(values.TN_in || 0), TN_out: Number(values.TN_out || 0), COD_in: Number(values.COD_in || 0), COD_out: Number(values.COD_out || 0), PAC: Number(values.PAC || 0), PAM: Number(values.PAM || 0), description: String(values.description || ""), notes: String(values.notes || "") };
}, { immediate: true });
watch(selectedNode, node => { description.value = node?.type || ""; }, { immediate: true });
watch(selectedZone, zone => { if (zone) { zoneName.value = zone.name; zoneColor.value = zone.color; } });
watch([nodes, pipes, zones], persist, { deep: true });
async function saveUnit() {
  if (!selectedUnit.value || isUploaded.value) return;
  busy.value = true;
  try { await store.updateProcessUnit({ ...form.value }); status.value = "工艺参数、说明和运行笔记已保存到 DEMO 后端"; }
  catch { status.value = store.error || "保存失败"; }
  finally { busy.value = false; }
}
onMounted(() => { if (store.config) loadLayout(); });
watch(() => store.config, config => { if (config && !loaded.value) loadLayout(); }, { immediate: true });
</script>
<template>
  <section class="process-editor" data-testid="process-editor">
    <div class="editor-toolbar">
      <label>新组件名称<input v-model="newName" /></label><label>组件类型<select v-model="newType"><option v-for="type in ['预处理','生物处理','深度处理','污泥处理','辅助设施','出水设施']" :key="type">{{ type }}</option></select></label><button @click="addComponent">添加组件</button>
      <label>组件说明<input v-model="description" :disabled="!selectedNode" /></label><button :disabled="!selectedNode" @click="updateDescription">修改说明</button>
    </div>
    <div class="editor-toolbar">
      <label>管线类型<select v-model="pipeMedium"><option v-for="type in ['水流','污泥','臭气','空气']" :key="type">{{ type }}</option></select></label><label>管线标注<input v-model="pipeLabel" /></label><label>起点<select v-model="pipeSource"><option value="">选择组件</option><option v-for="node in nodes" :key="node.id" :value="node.id">{{ node.name }}</option></select></label><label>终点<select v-model="pipeTarget"><option value="">选择组件</option><option v-for="node in nodes" :key="node.id" :value="node.id">{{ node.name }}</option></select></label><button @click="connect">连接组件</button><button :disabled="!selectedNodeId && !selectedPipeId && !selectedZoneId" @click="removeSelected">删除所选</button><button @click="clearCanvas">清空画布</button><button @click="restore()">恢复原始流程</button>
    </div>
    <div class="editor-toolbar zone-toolbar"><label>分区名称<input v-model="zoneName" /></label><label>分区颜色<input v-model="zoneColor" type="color" /></label><button @click="addZone">添加分区</button><button :disabled="!selectedZone" @click="renameZone">修改分区</button><button :disabled="!selectedZone" @click="removeSelected">删除分区</button><span>自定义组件、管线和分区保存在当前浏览器；原始单元由统一工艺状态管理。</span></div>
    <div class="editor-workspace">
      <div class="editor-canvas">
        <svg viewBox="0 0 1000 600" role="img" aria-label="可编辑二维水厂工艺流程">
          <defs><marker id="editor-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#68bfb6" /></marker></defs>
          <g v-for="zone in zones" :key="zone.id" @click="selectedZoneId = zone.id; selectedNodeId = ''; selectedPipeId = ''"><rect :x="zone.x" :y="zone.y" :width="zone.width" :height="zone.height" rx="12" :fill="zone.color" fill-opacity=".2" :stroke="zone.color" :stroke-width="selectedZoneId === zone.id ? 3 : 1.5" stroke-dasharray="7 5" /><text :x="zone.x + 12" :y="zone.y + 21" class="zone-label" :fill="zone.color">{{ zone.name }}</text></g>
          <g v-for="pipe in pipes" :key="pipe.id" class="editor-pipe" @click="selectedPipeId = pipe.id; selectedNodeId = ''; selectedZoneId = ''"><path :d="pipePath(pipe)" fill="none" :stroke="selectedPipeId === pipe.id ? '#f3cf73' : pipeColor(pipe.medium)" :stroke-width="selectedPipeId === pipe.id ? 5 : 3" marker-end="url(#editor-arrow)" /><text v-if="pipe.label" :x="pipeLabelPosition(pipe).x" :y="pipeLabelPosition(pipe).y" class="pipe-label">{{ pipe.label }} · {{ pipe.medium }}</text></g>
          <g v-for="node in nodes" :key="node.id" class="editor-node" :data-unit="node.id" :class="{ selected: selectedNodeId === node.id }" :style="nodeStyle(node)" @click="selectNode(node.id)"><rect :x="node.x - 74" :y="node.y - 30" width="148" height="60" rx="7" /><circle :cx="node.x - 57" :cy="node.y - 12" r="5" :fill="selectedUnit?.unit_id === node.id && selectedUnit?.status === 'stopped' ? '#db727a' : nodePalette(node).accent" /><text :x="node.x" :y="node.y - 2" text-anchor="middle" class="node-name">{{ node.name }}</text><text :x="node.x" :y="node.y + 17" text-anchor="middle" class="node-type" :fill="nodePalette(node).accent">{{ node.type }}</text></g>
        </svg>
        <p v-if="!nodes.length" class="editor-empty">画布已清空。点击“恢复原始流程”继续编辑。</p>
      </div>
      <aside class="editor-properties">
        <h3>工艺单元参数</h3><label>选择工艺单元<select :value="selectedNodeId" @change="selectNode(($event.target as HTMLSelectElement).value)"><option value="">自定义组件或无选择</option><option v-for="unit in store.state?.units || []" :key="unit.unit_id" :value="unit.unit_id">{{ unit.name }}</option></select></label>
        <button v-if="selectedUnit" class="primary" @click="store.locate(selectedUnit.unit_id,store.selectedSensorId); $router.push('/3d')">在三维水厂定位</button>
        <div v-if="selectedUnit && isUploaded" class="recorded-points">
          <h4>{{ store.state?.replay?.site }} · 只读采样</h4>
          <small v-if="store.state?.timestamp">{{ new Date(store.state.timestamp).toLocaleString("zh-CN") }}</small>
          <p v-if="!selectedUnit.sensors.length">本批次无测点</p>
          <button v-for="s in selectedUnit.sensors" :key="s.id" :aria-pressed="store.selectedSensorId === s.id"
            @click="store.selectSensor(selectedUnit.unit_id, s.id)">
            <strong>{{ s.name }}</strong>
            <span>{{ s.value ?? "缺测" }} {{ s.unit }} · {{ isHeld(s.sampled_at, store.state?.timestamp) ? '沿用 · ' : '' }}{{ s.quality_code }}</span>
            <small v-if="s.sampled_at">{{ new Date(s.sampled_at).toLocaleString('zh-CN') }} · 第 {{ s.source_row }} 行</small>
          </button>
          <p>回放仅读取上传数据。示范排放与运行参数编辑已关闭。</p>
        </div>
        <template v-else-if="selectedUnit"><div class="unit-readout"><span>示范排放（CO₂当量） <b>{{ selectedUnit.process_values?.emission_kg_co2eq || 0 }} kg CO₂e</b></span><span>数据质量 <b>{{ selectedUnit.data_quality_status }}</b></span></div><label>启用单元<select v-model="form.status" :disabled="isUploaded"><option value="running">启用</option><option value="stopped">停用</option></select></label><div class="editor-form-grid"><label>处理水量（m³/d）<input v-model.number="form.flow_m3_d" type="number" min="0" :disabled="isUploaded" /></label><label>能耗（kWh）<input v-model.number="form.energy_kwh" type="number" min="0" :disabled="isUploaded" /></label><template v-if="isBio"><label>TN 进水<input v-model.number="form.TN_in" type="number" :disabled="isUploaded" /></label><label>TN 出水<input v-model.number="form.TN_out" type="number" :disabled="isUploaded" /></label><label>COD 进水<input v-model.number="form.COD_in" type="number" :disabled="isUploaded" /></label><label>COD 出水<input v-model.number="form.COD_out" type="number" :disabled="isUploaded" /></label></template><label v-if="isDF">PAC<input v-model.number="form.PAC" type="number" :disabled="isUploaded" /></label><label v-if="isSludge">PAM<input v-model.number="form.PAM" type="number" :disabled="isUploaded" /></label></div><label>详情描述<textarea v-model="form.description" rows="3" :disabled="isUploaded" /></label><label>运行笔记<textarea v-model="form.notes" rows="3" :disabled="isUploaded" /></label><p class="unit-description">{{ selectedConfig?.parameter_source }}</p><button class="primary" :disabled="isUploaded || busy" @click="saveUnit">保存工艺单元参数</button><p v-if="isUploaded" class="readonly-note">UPLOADED 为只读回放，不能写入工艺参数。</p></template><div v-else class="editor-selection-help">选择画布中的原始工艺单元，可编辑启停、水量、能耗、水质、说明和运行笔记。自定义新增组件仅用于画布演示。</div>
      </aside>
    </div>
    <p class="editor-status" aria-live="polite">{{ status }}</p>
  </section>
</template>

