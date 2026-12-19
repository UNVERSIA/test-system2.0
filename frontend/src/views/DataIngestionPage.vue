<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import GatewayPreflight from "../components/virtual-plant/GatewayPreflight.vue";
import GatewayMonitor from "../components/virtual-plant/GatewayMonitor.vue";
import ReplayArchive from "../components/virtual-plant/ReplayArchive.vue";
import { useRouter } from "vue-router";
import { api } from "../api";
import { useVirtualPlantStore } from "../stores/virtualPlant";

type Mapping = {
  source_column: string;
  standard_tag: string | null;
  unit_id: string | null;
  equipment_id: string | null;
  source_unit: string | null;
  standard_unit: string | null;
  value_type: "numeric" | "status" | "text" | "timestamp";
  confidence: number;
};
type Issue = { code: string; severity: string; message: string; count: number; rows: number[]; details: Record<string, unknown> };

const router = useRouter();
const plant = useVirtualPlantStore();
const steps = ["上传文件", "识别格式", "水厂配置", "字段映射", "单位确认", "时间与时区", "质量审计", "查看问题", "确认标准化", "离线回放"];
const currentStep = ref(1);
const maxStep = ref(1);
const file = ref<File | null>(null);
const manifest = ref<any>(null);
const preview = ref<any>(null);
const detection = ref<any>(null);
const mappings = ref<Mapping[]>([]);
const conversion = ref<any>(null);
const audit = ref<any>(null);
const standardized = ref<any>(null);
const timestampColumn = ref("");
const timezone = ref("Asia/Shanghai");
const headerRows = ref(1);
const selectedSheet = ref("");
const site = ref("");
const plantId = ref("demo-virtual-plant-v1");
const mappingName = ref("deidentified-default-v2-1");
const startTime = ref("");
const endTime = ref("");
const busy = ref(false);
const error = ref("");
const notice = ref("");
const units = [
  ["coarse_screen", "粗格栅"], ["lift_station", "提升泵房"], ["fine_screen", "细格栅"], ["grit_chamber", "曝气沉砂池"],
  ["membrane_screen", "膜格栅"], ["anaerobic_tank", "厌氧池"], ["anoxic_tank", "缺氧池"], ["aerobic_tank", "好氧池"],
  ["mbr_tank", "MBR膜池"], ["blower_house", "鼓风机房"], ["sludge_workshop", "污泥处理车间"], ["df_system", "DF系统"],
  ["catalytic_oxidation", "催化氧化"], ["disinfection", "消毒接触池"], ["effluent_area", "出水区域"], ["odor_system", "除臭系统"],
];
const metrics = [
  "__ignore__", "flow", "level", "DO", "ORP", "pH", "temperature", "COD", "NH3N", "TN", "TP", "SS", "methane",
  "ch4_concentration", "gas_flow", "ventilation_flow", "gas_temperature", "gas_pressure", "blower_status", "blower_frequency",
  "blower_airflow", "blower_power", "pump_status", "pump_frequency", "pump_flow", "pump_power", "reflux_flow", "dosing", "sludge_wasting",
];
const standardUnits: Record<string, string> = {
  flow: "m³/d", level: "%", DO: "mg/L", ORP: "mV", pH: "pH", temperature: "°C", COD: "mg/L", NH3N: "mg/L", TN: "mg/L", TP: "mg/L", SS: "mg/L",
  methane: "mg/L", ch4_concentration: "%vol", gas_flow: "m³/h", ventilation_flow: "m³/h", gas_temperature: "°C", gas_pressure: "kPa",
  blower_frequency: "Hz", blower_airflow: "m³/h", blower_power: "kW", pump_frequency: "Hz", pump_flow: "m³/d", pump_power: "kW", reflux_flow: "m³/d", dosing: "kg/d", sludge_wasting: "m³/d",
};
const issues = computed<Issue[]>(() => audit.value?.issues || []);
const mappedFields = computed(() => [...new Set(mappings.value.filter(item => item.standard_tag && !item.standard_tag.startsWith("__")).map(item => item.standard_tag))]);
const missingFields = computed(() => audit.value?.missing_fields || detection.value?.missing_fields || []);
const auditUrl = computed(() => manifest.value ? `${api.defaults.baseURL}/virtual-plant/ingestion/imports/${manifest.value.import_id}/audit?fmt=html` : "");
const previewColumns = computed(() => (preview.value?.columns || []).slice(0, 8));
const previewRows = computed(() => (preview.value?.rows || []).slice(0, 8));
const maxObservedAlignmentSeconds = computed(() => {
  const differences = audit.value?.methane_alignment?.nearest_time_differences_s || [];
  return differences.length ? Math.max(...differences) : null;
});

function errorMessage(reason: any) {
  return reason?.response?.data?.detail || reason?.message || "操作失败";
}
function go(step: number) {
  currentStep.value = step;
  maxStep.value = Math.max(maxStep.value, step);
  error.value = "";
  notice.value = "";
}
function selectedFile(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] || null;
  notice.value = file.value ? `已选择 ${file.value.name}，上传前请确认数据已获授权并脱敏。` : "";
}
async function upload() {
  if (!file.value) { error.value = "请先选择CSV或XLSX文件"; return; }
  busy.value = true; error.value = "";
  try {
    const body = new FormData(); body.append("file", file.value);
    manifest.value = (await api.post("/virtual-plant/ingestion/upload", body)).data;
    selectedSheet.value = manifest.value.sheets[0];
    const response = await api.post("/virtual-plant/ingestion/preview", { import_id: manifest.value.import_id, sheet_name: selectedSheet.value, header_rows: headerRows.value });
    preview.value = response.data;
    notice.value = "原始文件已隔离保存并记录SHA-256；尚未将其分类为真实水厂数据。";
    go(2);
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
const availableMappings = ref<string[]>([]);
const selectedReusable = ref("");
async function loadMappingNames() {
  availableMappings.value = (await api.get("/virtual-plant/ingestion/mappings")).data;
}
async function detect() {
  if (!manifest.value) return;
  busy.value = true; error.value = "";
  try {
    preview.value = (await api.post("/virtual-plant/ingestion/preview", { import_id: manifest.value.import_id, sheet_name: selectedSheet.value, header_rows: headerRows.value })).data;
    detection.value = (await api.post("/virtual-plant/ingestion/detect", { import_id: manifest.value.import_id, sheet_name: selectedSheet.value, header_rows: headerRows.value })).data;
    mappings.value = detection.value.mappings;
    timestampColumn.value = detection.value.timestamp_column || "";
    await loadMappingNames();
    notice.value = `识别为${detection.value.layout === "long" ? "长表" : "宽表"}；请检查自动映射，不准确的字段必须手工修正。`;
    go(3);
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
function metricChanged(item: Mapping) {
  if (!item.standard_tag) return;
  item.standard_unit = standardUnits[item.standard_tag] || null;
  item.value_type = item.standard_tag.includes("status") ? "status" : item.standard_tag.startsWith("__") ? "text" : "numeric";
}
async function reuseMapping() {
  if (!manifest.value || !selectedReusable.value) return;
  busy.value = true; error.value = "";
  try {
    const saved = (await api.get(`/virtual-plant/ingestion/mappings/${encodeURIComponent(selectedReusable.value)}`, { params: { import_id: manifest.value.import_id } })).data;
    selectedSheet.value = saved.sheet_name || selectedSheet.value;
    headerRows.value = saved.header_rows;
    timestampColumn.value = saved.timestamp_column;
    timezone.value = saved.timezone;
    mappings.value = saved.mappings;
    mappingName.value = selectedReusable.value;
    notice.value = `已载入映射 ${selectedReusable.value}；请按当前文件重新核对后再保存。`;
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
async function saveMapping() {
  if (!timestampColumn.value) throw new Error("请明确时间戳列");
  const timestampMapping = mappings.value.find(item => item.standard_tag === "__timestamp__");
  if (timestampMapping && timestampMapping.source_column !== timestampColumn.value) timestampMapping.standard_tag = "__ignore__";
  const selected = mappings.value.find(item => item.source_column === timestampColumn.value);
  if (selected) { selected.standard_tag = "__timestamp__"; selected.value_type = "timestamp"; }
  const payload = {
    import_id: manifest.value.import_id, sheet_name: selectedSheet.value, header_rows: headerRows.value,
    timestamp_column: timestampColumn.value, timezone: timezone.value, mappings: mappings.value, mapping_name: mappingName.value || null,
  };
  const response = (await api.post("/virtual-plant/ingestion/mapping", payload)).data;
  await loadMappingNames();
  return response;
}
async function previewUnits() {
  busy.value = true; error.value = "";
  try {
    await saveMapping();
    conversion.value = (await api.post("/virtual-plant/ingestion/units/preview", { import_id: manifest.value.import_id })).data;
    notice.value = `生成 ${conversion.value.records.length} 条预览记录；所有换算仅来自后端集中单位字典。`;
    go(6);
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
async function runAudit() {
  busy.value = true; error.value = "";
  try {
    await saveMapping();
    audit.value = (await api.post("/virtual-plant/ingestion/audit", { import_id: manifest.value.import_id, max_alignment_seconds: 90 })).data;
    notice.value = "审计完成：缺失值未补零，异常值未删除，未默认执行线性插值。";
    go(7);
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
async function standardize() {
  busy.value = true; error.value = "";
  try {
    standardized.value = (await api.post("/virtual-plant/ingestion/standardize", { import_id: manifest.value.import_id, site: site.value.trim() || "未分配" })).data;
    notice.value = `已导出 ${standardized.value.standardized_records} 条标准化记录，可进入离线回放。`;
    go(10);
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
async function enterReplay() {
  if (!manifest.value) return;
  busy.value = true; error.value = "";
  try {
    await api.post("/virtual-plant/ingestion/replay/sessions", {
      import_id: manifest.value.import_id,
      start: startTime.value ? new Date(startTime.value).toISOString() : null,
      end: endTime.value ? new Date(endTime.value).toISOString() : null,
    });
    await plant.initialize(true);
    await router.push("/3d");
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
async function deleteImport() {
  if (!manifest.value || !window.confirm("确认删除本次导入的原始文件、标准化结果、隔离数据和审计文件？此操作不可撤销。")) return;
  busy.value = true;
  try {
    await api.delete(`/virtual-plant/ingestion/imports/${manifest.value.import_id}`);
    manifest.value = null; preview.value = null; detection.value = null; conversion.value = null; audit.value = null; standardized.value = null; mappings.value = [];
    file.value = null; go(1); maxStep.value = 1; notice.value = "本次导入产生的临时文件已全部删除。";
    await plant.initialize(true);
  } catch (reason) { error.value = errorMessage(reason); } finally { busy.value = false; }
}
function valueText(value: unknown) {
  return value === null || value === undefined || value === "" ? "无记录" : String(value);
}
onMounted(() => plant.initialize());
</script>

<template>
  <section class="ingestion-page" data-testid="data-ingestion-workbench">
    <header class="ingestion-heading">
      <div><span class="section-kicker">DATA / REPLAY</span><h2>运行数据接入与历史回放</h2><p>数据保存在本机。请选择已获授权、已脱敏的文件，或继续查看历史批次。</p></div>
      <div class="ingestion-mode"><small>当前数据模式</small><strong data-testid="current-data-mode">{{ plant.state?.data_mode || "DEMO" }}</strong><span>{{ manifest?.source_classification || "NO_REAL_DATA_AVAILABLE" }}</span></div>
    </header>

    <GatewayMonitor /><GatewayPreflight />
    <nav class="ingestion-steps" aria-label="数据接入步骤">
      <button v-for="(label, index) in steps" :key="label" :class="{ active: currentStep === index + 1, complete: currentStep > index + 1 }" :disabled="index + 1 > maxStep" @click="go(index + 1)"><i>{{ index + 1 }}</i><span>{{ label }}</span></button>
    </nav>

    <div class="ingestion-status-strip">
      <span>原始数据保留 <b>{{ manifest?.raw_preserved ? "是（隔离目录）" : "尚未上传" }}</b></span>
      <span>已映射字段 <b>{{ mappedFields.length }}</b></span>
      <span>缺失字段 <b data-testid="missing-fields">{{ missingFields.length }}</b></span>
      <span>单位转换 <b>{{ conversion?.transformations?.length || 0 }} 类</b></span>
      <span>隔离行 <b>{{ audit?.quarantined_rows ?? conversion?.quarantined_rows ?? "—" }}</b></span>
      <span>质量等级 <b data-testid="quality-grade">{{ audit?.grade || "待审计" }}</b></span>
      <span>甲烷排放计算 <b :class="audit?.methane_prerequisites?.calculation_allowed ? 'ok' : 'blocked'">{{ audit ? (audit.methane_prerequisites.calculation_allowed ? "满足条件" : "禁止") : "待审计" }}</b></span>
    </div>

    <div class="ingestion-layout">
      <main class="ingestion-stage">
        <section v-if="currentStep === 1" class="ingestion-card">
          <div class="card-heading"><span>01</span><div><h3>上传脱敏运行数据</h3><p>支持CSV / XLSX，最大25 MiB；拒绝XLSM、宏、可执行文件和路径穿越文件名。</p></div></div>
          <label class="ingestion-file"><input data-testid="ingest-file-input" type="file" accept=".csv,.xlsx" @change="selectedFile"><strong>{{ file?.name || "选择 CSV 或 XLSX 文件" }}</strong><small>{{ file ? `${(file.size / 1024).toFixed(1)} KiB` : "中文或英文表头 · 宽表或长表 · 多Sheet" }}</small></label>
          <div class="privacy-note"><strong>数据来源须核实</strong><p>可使用随附合成样例验证流程。上传文件与历史批次的来源需要单独核实。</p></div>
          <button class="ingestion-primary" data-testid="upload-button" :disabled="busy || !file" @click="upload">{{ busy ? "正在安全上传…" : "上传并保留原始文件" }}</button>
          <ReplayArchive :disabled="busy" />
        </section>

        <section v-else-if="currentStep === 2" class="ingestion-card">
          <div class="card-heading"><span>02</span><div><h3>识别文件结构</h3><p>选择Sheet和表头层数，检查展开后的列名与原始预览。</p></div></div>
          <div class="ingestion-form-grid"><label>数据Sheet<select v-model="selectedSheet"><option v-for="sheet in manifest?.sheets || []" :key="sheet">{{ sheet }}</option></select></label><label>表头层数<select v-model.number="headerRows"><option :value="1">单层表头</option><option :value="2">双层表头</option></select></label></div>
          <div class="ingestion-table-wrap"><table><thead><tr><th v-for="column in previewColumns" :key="column">{{ column }}</th></tr></thead><tbody><tr v-for="(row, index) in previewRows" :key="index"><td v-for="column in previewColumns" :key="column">{{ valueText(row[column]) }}</td></tr></tbody></table></div>
          <button class="ingestion-primary" data-testid="detect-button" :disabled="busy" @click="detect">识别格式与字段</button>
        </section>

        <section v-else-if="currentStep === 3" class="ingestion-card">
          <div class="card-heading"><span>03</span><div><h3>选择水厂配置</h3><p>配置只提供脱敏工艺单元、设备和拓扑，不向UPLOADED模式注入DEMO初值。</p></div></div>
          <label class="ingestion-select-label">归档厂站<input v-model.trim="site" maxlength="64" placeholder="使用脱敏代号，如北区一厂" /></label>
          <small>厂站仅用于归档检索，不改变工艺拓扑。留空归入未分配。</small>
          <label class="ingestion-select-label">水厂配置<select v-model="plantId"><option value="demo-virtual-plant-v1">寻清问碳示范配置（仅拓扑与单元字典）</option></select></label>
          <dl class="ingestion-definition"><dt>工艺单元</dt><dd>{{ plant.config?.units.length || 16 }} 个</dd><dt>工艺连接</dt><dd>{{ plant.config?.connections.length || 18 }} 条</dd><dt>数据模式</dt><dd>确认标准化后切换为UPLOADED</dd></dl>
          <button class="ingestion-primary" @click="go(4)">确认配置并检查映射</button>
        </section>

        <section v-else-if="currentStep === 4" class="ingestion-card wide">
          <div class="card-heading"><span>04</span><div><h3>字段映射</h3><p>逐列确认指标、工艺单元和原单位；__ignore__ 表示不进入回放。</p></div></div>
          <div v-if="availableMappings.length" class="ingestion-actions">
            <label class="ingestion-select-label">载入已保存映射
              <select v-model="selectedReusable" data-testid="reusable-mapping-select">
                <option value="">请选择映射</option>
                <option v-for="name in availableMappings" :key="name" :value="name">{{ name }}</option>
              </select>
            </label>
            <button
              type="button"
              class="ingestion-secondary"
              data-testid="reuse-mapping"
              :disabled="busy || !selectedReusable"
              @click="reuseMapping"
            >载入并重新核对</button>
          </div>
          <div class="ingestion-table-wrap"><table data-testid="mapping-table"><thead><tr><th>原始列</th><th>标准指标</th><th>工艺单元</th><th>原单位</th><th>标准单位</th></tr></thead><tbody><tr v-for="item in mappings" :key="item.source_column"><td>{{ item.source_column }}</td><td><select v-model="item.standard_tag" :disabled="item.standard_tag?.startsWith('__') && item.standard_tag !== '__ignore__'" @change="metricChanged(item)"><option v-for="metric in (item.standard_tag?.startsWith('__') ? [item.standard_tag, ...metrics] : metrics)" :key="metric" :value="metric">{{ metric }}</option></select></td><td><select v-if="item.standard_tag && !item.standard_tag.startsWith('__')" v-model="item.unit_id"><option :value="null">未映射</option><option v-for="unit in units" :key="unit[0]" :value="unit[0]">{{ unit[1] }}</option></select><span v-else>—</span></td><td><input v-if="item.standard_tag && !item.standard_tag.startsWith('__')" v-model="item.source_unit" placeholder="缺省用标准单位"><span v-else>—</span></td><td>{{ item.standard_unit || "—" }}</td></tr></tbody></table></div>
          <button class="ingestion-primary" @click="go(5)">确认字段映射</button>
        </section>

        <section v-else-if="currentStep === 5" class="ingestion-card wide">
          <div class="card-heading"><span>05</span><div><h3>单位确认与转换预览</h3><p>不允许在页面或路由中零散换算；不兼容单位会进入隔离并说明量纲错误。</p></div></div>
          <label class="ingestion-select-label">映射保存名称<input v-model="mappingName" maxlength="80"></label>
          <div v-if="conversion" class="ingestion-table-wrap"><table><thead><tr><th>时间(UTC)</th><th>单元</th><th>指标</th><th>原始值</th><th>标准值</th><th>单位</th></tr></thead><tbody><tr v-for="record in conversion.records.slice(0, 16)" :key="`${record.source_row}-${record.unit_id}-${record.standard_tag}`"><td>{{ record.timestamp }}</td><td>{{ record.unit_id }}</td><td>{{ record.standard_tag }}</td><td>{{ valueText(record.original_value) }}</td><td>{{ valueText(record.value ?? record.status_value) }}</td><td>{{ record.unit || "—" }}</td></tr></tbody></table></div>
          <button class="ingestion-primary" :disabled="busy" @click="previewUnits">保存映射并生成转换预览</button>
        </section>

        <section v-else-if="currentStep === 6" class="ingestion-card">
          <div class="card-heading"><span>06</span><div><h3>时间戳与时区确认</h3><p>本地时间按明确时区转换UTC；系统不会自动修复TDLAS或SCADA时钟。</p></div></div>
          <div class="ingestion-form-grid"><label>时间戳列<select v-model="timestampColumn"><option value="">请选择</option><option v-for="column in detection?.columns || []" :key="column">{{ column }}</option></select></label><label>原始时间时区<select v-model="timezone"><option>Asia/Shanghai</option><option>Asia/Hong_Kong</option><option>UTC</option></select></label></div>
          <div class="privacy-note"><strong>不伪造采样频率</strong><p>秒、分钟、小时、日级数据仅按原时间戳回放；月度或低频数据不会支持分钟级动态仿真。</p></div>
          <button class="ingestion-primary" data-testid="audit-button" :disabled="busy" @click="runAudit">保存映射并执行质量审计</button>
        </section>

        <section v-else-if="currentStep === 7" class="ingestion-card wide">
          <div class="card-heading"><span>07</span><div><h3>数据质量审计</h3><p>机器可读JSON与用户可读HTML / Markdown报告已同时生成。</p></div></div>
          <div v-if="audit" data-testid="quality-report" class="quality-summary"><div><small>质量等级</small><strong>{{ audit.grade }}</strong></div><div><small>时间戳解析率</small><strong>{{ (audit.timestamp_parse_rate * 100).toFixed(1) }}%</strong></div><div><small>缺失率</small><strong>{{ (audit.missing_rate * 100).toFixed(1) }}%</strong></div><div><small>重复时间戳</small><strong>{{ audit.duplicate_timestamps }}</strong></div><div><small>越界 / 突变</small><strong>{{ audit.out_of_range_values }} / {{ audit.spike_values }}</strong></div><div><small>对齐成功率</small><strong>{{ audit.methane_alignment ? (audit.methane_alignment.alignment_success_rate * 100).toFixed(1) + '%' : '无甲烷记录' }}</strong></div></div>
          <div v-if="audit" class="methane-gate"><strong>甲烷质量排放计算：{{ audit.methane_prerequisites.calculation_allowed ? "允许" : "禁止" }}</strong><p v-for="reason in audit.methane_prerequisites.reasons" :key="reason">{{ reason }}</p></div>
          <div class="ingestion-actions"><a v-if="auditUrl" class="ingestion-secondary" :href="auditUrl" target="_blank" rel="noopener">打开HTML审计报告</a><button class="ingestion-primary" @click="go(8)">查看问题与隔离记录</button></div>
        </section>

        <section v-else-if="currentStep === 8" class="ingestion-card wide">
          <div class="card-heading"><span>08</span><div><h3>问题、缺失与处理记录</h3><p>异常值只标记，不直接删除；隔离行保留原始内容和原因。</p></div></div>
          <div class="issue-list" data-testid="issue-list"><article v-for="issue in issues" :key="issue.code" :class="issue.severity"><div><strong>{{ issue.code }}</strong><span>{{ issue.count }} 项 / 行</span></div><p>{{ issue.message }}</p><small v-if="issue.rows?.length">源行：{{ issue.rows.slice(0, 20).join('、') }}</small></article></div>
          <h4 class="subsection-title">文件未提供的字段（不会用DEMO值补齐）</h4><p class="missing-field-list">{{ missingFields.join('、') || '无' }}</p>
          <button class="ingestion-primary" @click="go(9)">已查看问题，进入标准化确认</button>
        </section>

        <section v-else-if="currentStep === 9" class="ingestion-card">
          <div class="card-heading"><span>09</span><div><h3>确认标准化</h3><p>导出带时区、单元、指标、原值、质量码和源行号的长表；原始文件保持不变。</p></div></div>
          <dl class="ingestion-definition"><dt>唯一导入ID</dt><dd>{{ manifest?.import_id }}</dd><dt>SHA-256</dt><dd class="hash">{{ manifest?.sha256 }}</dd><dt>映射 / 转换版本</dt><dd>{{ manifest?.mapping_version }} / {{ manifest?.conversion_version }}</dd><dt>缺失处理</dt><dd>保留空值，不补零、不默认插值</dd></dl>
          <button class="ingestion-primary" data-testid="standardize-button" :disabled="busy" @click="standardize">确认并导出标准化数据</button>
        </section>

        <section v-else class="ingestion-card">
          <div class="card-heading"><span>10</span><div><h3>进入UPLOADED离线回放</h3><p>3D、2D、指标卡、趋势、设备、甲烷风险、告警和事件日志将读取同一后端会话。</p></div></div>
          <div class="ingestion-form-grid"><label>开始时间（可选）<input v-model="startTime" type="datetime-local"></label><label>结束时间（可选）<input v-model="endTime" type="datetime-local"></label></div>
          <div class="privacy-note"><strong>{{ standardized?.standardized_records || 0 }} 条标准化记录 · 质量等级 {{ standardized?.grade }}</strong><p>缺失指标将显示“无测点”或“无记录”；UPLOADED为只读回放，不能应用DEMO设备调整。</p></div>
          <button class="ingestion-primary" data-testid="enter-replay" :disabled="busy" @click="enterReplay">创建回放会话并进入3D水厂</button>
        </section>
      </main>

      <aside class="ingestion-aside">
        <section><h3>本次导入</h3><dl><dt>导入ID</dt><dd>{{ manifest?.import_id?.slice(0, 12) || "—" }}</dd><dt>原始文件</dt><dd>{{ manifest?.original_filename || "—" }}</dd><dt>文件大小</dt><dd>{{ manifest ? `${(manifest.size_bytes / 1024).toFixed(1)} KiB` : "—" }}</dd><dt>原始数据</dt><dd>{{ manifest ? "隔离保留" : "—" }}</dd><dt>当前步骤</dt><dd>{{ currentStep }} / 10 · {{ steps[currentStep - 1] }}</dd></dl></section>
        <section><h3>数据边界</h3><ul><li>原始与派生数据分离</li><li>真实数据目录默认忽略</li><li>不记录敏感值到普通日志</li><li>不宣称完成真实水厂校准</li><li>LIVE仍未接入</li></ul></section>
        <section v-if="audit?.methane_alignment"><h3>TDLAS / SCADA</h3><dl><dt>对齐前后</dt><dd>{{ audit.methane_alignment.before_methane_records }} → {{ audit.methane_alignment.after_records }}</dd><dt>实测最大时间差</dt><dd>{{ maxObservedAlignmentSeconds === null ? "无匹配" : `${maxObservedAlignmentSeconds}s` }}</dd><dt>允许时间差</dt><dd>{{ audit.methane_alignment.max_allowed_time_difference_s }}s</dd><dt>未匹配</dt><dd>{{ audit.methane_alignment.unmatched_records.length }}</dd></dl><p>{{ audit.methane_alignment.clock_offset_hint }}</p></section>
        <button v-if="manifest" class="ingestion-danger" :disabled="busy" @click="deleteImport">删除本次导入全部临时文件</button>
      </aside>
    </div>
    <footer class="ingestion-footer"><button :disabled="currentStep === 1 || busy" @click="go(currentStep - 1)">返回上一步</button><p v-if="notice" class="ingestion-notice">{{ notice }}</p><p v-if="error" class="ingestion-error" role="alert">{{ error }}</p></footer>
  </section>
</template>
