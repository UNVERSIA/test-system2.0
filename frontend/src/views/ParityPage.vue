<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api } from "../api";
import { useAppDataStore } from "../stores/appData";
import { useSettingsStore } from "../stores/settings";
import MethaneInventory from "../components/MethaneInventory.vue";
import TrendChart from "../components/TrendChart.vue";
import PeriodStudy from "../components/virtual-plant/PeriodStudy.vue";
import SankeyChart from "../components/SankeyChart.vue";

type Row = Record<string, any>;
const route = useRoute();
const data = useAppDataStore();
const settings = useSettingsStore();
const path = computed(() => String(route.meta.path));
const title = computed(() => String(route.meta.title));
const busy = ref(false);
const status = ref("");
const calculated = computed(() => data.calculated);
const factors = ref<Row[]>([]);
const factorHistory = ref<Row[]>([]);
const fallbackMode = ref(false);
const factorType = ref("电力");
const factorValue = ref(0.5366);
const factorYear = ref(2024);
const exportFormat = ref<"csv" | "excel">("csv");
const optimization = ref<Row | null>(null);
const prediction = ref<Row[]>([]);
const historyPrediction = ref<Row[]>([]);
const predictionMonths = ref(12);
const predictionMode = ref("");
const predictionRange = ref<Row>({});
const historyRange = ref<Row>({});
const modelStatus = ref("模型尚未加载");
const techResult = ref<Row[]>([]);
const selectedTechs = ref(["厌氧消化产沼", "光伏发电", "高效曝气"]);
const selectedTech = ref("厌氧消化产沼");
const accountTechs = ref<string[]>([]);
const accountMetrics = ref<Row>({});
const customFormula = ref({ name: "单位水处理甲烷排放", expression: "energy * 0.9419 / water_flow" });
const formulaVariables = ref<Record<string, number>>({ water_flow: 10000, energy: 2500, chemicals: 0, pac: 0, pam: 0, naclo: 0, tn_in: 40, tn_out: 20, cod_in: 200, cod_out: 50 });
const formulaResult = ref<number | null>(null);
const formulaHistory = ref<Row[]>([]);
const offsets = ref({ biogas: 1000, solar: 500, heatpump: 300, sludge: 200 });
const techOptions = ["厌氧消化产沼", "光伏发电", "高效曝气", "热泵技术", "污泥干化", "沼气发电"];
const techDescriptions: Record<string, string> = {
  厌氧消化产沼: "利用污泥厌氧消化产生沼气发电，减少外购电力碳排放",
  光伏发电: "在厂区屋顶安装光伏板，利用太阳能发电抵消部分电力碳排放",
  高效曝气: "采用微孔曝气、变频控制等技术，降低生物处理单元能耗",
  热泵技术: "利用污水余热进行加热，减少辅助加热设备能耗",
  污泥干化: "污泥干化后资源化利用，减少污泥处置碳排放",
  沼气发电: "收集处理过程中产生的沼气进行发电，实现能源回收",
};
const techDetails: Record<string, string[]> = {
  厌氧消化产沼: ["15000 kg CO₂e", "500 万元", "5 年", "高", "25%", "30%"],
  光伏发电: ["8000 kg CO₂e", "300 万元", "8 年", "中", "15%", "40%"],
  高效曝气: ["6000 kg CO₂e", "200 万元", "4 年", "高", "20%", "10%"],
  热泵技术: ["4500 kg CO₂e", "150 万元", "6 年", "中", "12%", "15%"],
  污泥干化: ["3000 kg CO₂e", "100 万元", "7 年", "低", "8%", "5%"],
  沼气发电: ["12000 kg CO₂e", "400 万元", "5 年", "高", "20%", "35%"],
};
const techDetailLabels = ["预计年减排量", "投资成本", "投资回收期", "适用性", "甲烷减排贡献率", "能源中和率"];
function n(value: any) { const result = Number(value); return Number.isFinite(result) ? result : 0; }
function fmt(value: any, digits = 2) { return n(value).toLocaleString("zh-CN", { maximumFractionDigits: digits }); }
function sum(key: string) { return calculated.value.reduce((total, row) => total + n(row[key]), 0); }
function errorText(error: any, fallback: string) { return error?.response?.data?.detail || error?.message || fallback; }
function sample(rows: Row[], maximum = 120) { if (rows.length <= maximum) return rows; const step = (rows.length - 1) / (maximum - 1); return Array.from({ length: maximum }, (_, index) => rows[Math.round(index * step)]); }
const zoneKeys: Record<string, string> = { 预处理区: "pre_CO2eq", 生物处理区: "bio_CO2eq", 深度处理区: "depth_CO2eq", 泥处理区: "sludge_CO2eq", 出水区: "effluent_CO2eq", 除臭系统: "deodorization_CO2eq" };
const zoneTotals = computed(() => Object.entries(zoneKeys).map(([name, key]) => ({ name, value: sum(key) })));
const maxZone = computed(() => Math.max(1, ...zoneTotals.value.map(item => item.value)));
const ranking = computed(() => [...zoneTotals.value].sort((a, b) => b.value - a.value));
const directTotal = computed(() => sum("N2O_CO2eq") + sum("CH4_CO2eq"));
const indirectTotal = computed(() => sum("energy_CO2eq") + sum("chemicals_CO2eq"));
const accountRows = computed(() => zoneTotals.value.map((item, index) => {
  const ratio = item.value / Math.max(sum("total_CO2eq"), 1);
  const offset = n(accountMetrics.value["总甲烷抵消量_kgCO2eq"]) * ratio;
  return { ...item, offset, net: item.value - offset, share: ratio * 100 };
}));
const accountTrend = computed(() => sample(calculated.value).map(row => ({ label: String(row["日期"] || "").slice(0, 10), value: n(row.total_CO2eq) })));
const metricLabels: Record<string, string> = { "总甲烷排放量_kgCO2eq": "总排放（CO₂当量）", "总甲烷抵消量_kgCO2eq": "总抵消（CO₂当量）", "净甲烷排放量_kgCO2eq": "净排放（CO₂当量）", "总处理水量_m3": "处理水量", "单位水量甲烷排放_kgCO2eq/m3": "单位排放（kg CO₂e/m³）", "甲烷效率_m3/kgCO2eq": "甲烷效率（m³/kg CO₂e）", "能源中和率_%": "能源中和率", "甲烷减排率_%": "减排率" };
const metricEntries = computed(() => Object.entries(accountMetrics.value).map(([key, value]) => ({ key, label: metricLabels[key] || key.replace(/_/g, " / "), value })));
const totalOffset = computed(() => offsets.value.biogas * 2.5 + offsets.value.solar * .85 + offsets.value.heatpump * 1.2 + offsets.value.sludge * .3);
const strategies = computed<Row[]>(() => Object.entries(optimization.value?.strategy_comparison || {}).map(([name, value]): Row => ({ name, ...(value as Row) })));
const sensitivityPoints = computed(() => (optimization.value?.sensitivity || []).map((row: Row) => ({ label: `${fmt(row.adjustment_percent, 0)}%`, value: n(row.reduction_percent) })));
const historicalPoints = computed(() => sample(historyPrediction.value).map(row => ({ label: String(row["日期"] || "").slice(0, 10), value: n(row.total_CO2eq) })));
const predictionPoints = computed(() => sample(prediction.value).map(row => ({ label: String(row["日期"] || row.ds || "").slice(0, 10), value: n(row.predicted_CO2eq ?? row.predicted_emission ?? row.value) })));
const factorTrend = computed(() => factorHistory.value.map(row => ({ label: String(row.effective_date || "").slice(0, 4), value: n(row.factor_value) })));
const techColumns = ["技术名称", "减排量_kgCO2eq", "投资成本_万元", "回收期_年", "适用性", "甲烷减排贡献率_%", "能源中和率_%"];
async function ensureCalculated() { if (!data.hasData) await data.simulate(); if (!data.calculated.length) await data.calculate(); }
async function calculateStages() {
  busy.value = true; status.value = "正在执行直接、间接与工艺单元核算…";
  try {
    if (!data.hasData) await data.simulate();
    await api.post("/carbon/direct", { records: data.records });
    await api.post("/carbon/indirect", { records: data.records });
    await data.calculate();
    status.value = `三阶段核算完成，共 ${data.calculated.length} 条记录`;
    if (path.value === "account") await loadMetrics();
  } catch (error) { status.value = errorText(error, "核算失败"); }
  finally { busy.value = false; }
}
async function loadMetrics() {
  if (!data.hasData) return;
  const response = await api.post("/carbon/metrics", { records: data.records, tech_applied: accountTechs.value });
  accountMetrics.value = response.data || {};
}
async function runOptimization() {
  busy.value = true;
  try {
    await ensureCalculated();
    optimization.value = (await api.post("/optimization/analyze", { records: data.records, target_reduction: .1, scenario: { aeration_adjust: settings.aerationAdjust, pac_adjust: settings.pacAdjust, sludge_ratio: settings.sludgeRatio }, sensitivity_parameter: "电耗(kWh)" })).data;
    status.value = "参数优化、情景、敏感性及建议分析完成";
  } catch (error) { status.value = errorText(error, "优化分析失败"); }
  finally { busy.value = false; }
}
async function loadModel() {
  try { modelStatus.value = (await api.post("/prediction/load")).data.message; }
  catch (error) { modelStatus.value = errorText(error, "模型加载失败"); }
}
async function trainModel() {
  busy.value = true;
  try { await ensureCalculated(); const response = await api.post("/prediction/train", { records: data.records }); modelStatus.value = response.data.message || "模型训练完成"; }
  catch (error) { modelStatus.value = errorText(error, "模型训练失败"); }
  finally { busy.value = false; }
}
async function runPrediction() {
  busy.value = true;
  try {
    await ensureCalculated();
    const response = await api.post("/prediction/predict", { records: data.records, months: predictionMonths.value });
    prediction.value = response.data.records || []; historyPrediction.value = response.data.history_records || [];
    predictionRange.value = response.data.prediction_range || {}; historyRange.value = response.data.history_range || {};
    predictionMode.value = response.data.mode || "fallback"; modelStatus.value = response.data.message;
    status.value = `预测完成，共 ${prediction.value.length} 个时间点`;
  } catch (error) { modelStatus.value = errorText(error, "预测失败"); }
  finally { busy.value = false; }
}
async function compareTech() {
  if (!selectedTechs.value.length) { status.value = "请至少选择一种技术"; return; }
  busy.value = true;
  try { techResult.value = (await api.post("/technology/compare", { tech_list: selectedTechs.value, records: data.records, water_flow: 10000 })).data.records || []; status.value = "技术对比分析完成"; }
  catch (error) { status.value = errorText(error, "技术对比失败"); }
  finally { busy.value = false; }
}
async function loadFactors() {
  try {
    const response = await api.get("/factors"); factors.value = response.data.records || []; fallbackMode.value = Boolean(response.data.fallback_mode);
    factorHistory.value = (await api.get("/factors/history", { params: { factor_type: "电力", region: "中国" } })).data.records || [];
    status.value = `已加载 ${factors.value.length} 条因子`;
  } catch (error) { status.value = errorText(error, "因子库加载失败"); }
}
async function updateFactor() {
  if (fallbackMode.value) return;
  busy.value = true;
  try {
    const units: Record<string, string> = { 电力: "kgCO2/kWh", N2O: "kgCO2/kgN2O", CH4: "kgCO2/kgCH4" };
    await api.post("/factors", { factor_type: factorType.value, factor_value: factorValue.value, unit: units[factorType.value] || "kgCO2/kg", region: "中国", effective_date: `${factorYear.value}-01-01`, expiry_date: `${factorYear.value}-12-31`, data_source: "用户输入（需核对权威来源）", description: `${factorYear.value}年${factorType.value}排放因子`, change_reason: "因子库页面手动更新" });
    await loadFactors(); status.value = `已更新 ${factorType.value} ${factorYear.value} 年因子`;
  } catch (error) { status.value = errorText(error, "因子更新失败"); }
  finally { busy.value = false; }
}
function exportFactors() { window.open(`${api.defaults.baseURL}/factors/export?format=${exportFormat.value}`, "_blank"); }
async function evaluateFormula() {
  try { const response = await api.post("/formulas/evaluate", { ...customFormula.value, variables: formulaVariables.value }); formulaResult.value = n(response.data.result?.result); formulaHistory.value = response.data.history || []; status.value = `公式“${customFormula.value.name}”已计算并保存`; }
  catch (error) { formulaResult.value = null; status.value = errorText(error, "公式计算失败"); }
}
async function loadFormulaHistory() { try { formulaHistory.value = (await api.get("/formulas/history")).data.history || []; } catch { /* visible on calculation */ } }
watch(path, next => { status.value = ""; if (next === "factors") void loadFactors(); if (next === "account") void loadFormulaHistory(); }, { immediate: true });
watch(accountTechs, () => { if (path.value === "account" && data.hasData) void loadMetrics(); });
</script>
<template>
  <section class="page parity-page">
    <header class="parity-heading"><div><span class="section-kicker">{{path==='optimization'?'寻清问碳 / 历史工况复核':'原系统功能 / 完整迁移'}}</span><h2>{{ title }}</h2></div><span v-if="path!=='optimization'" class="data-badge">{{ data.dataSource }}</span></header>
    <MethaneInventory v-if="path==='footprint' || path==='factors'" />
    <p v-if="path!=='assistant'" class="method-note">旧版工作台下列 COD 估算、因子记录和衍生预测仅供情景演示，未按企业报告标准核定。历史 MCF 0.003 不能作集中式好氧默认值。</p>
    <div v-if="path === 'footprint'" class="parity-grid two-col">
      <article class="panel full-width"><div class="panel-heading"><h3>直接、间接与工艺单元核算</h3><button :disabled="busy" @click="calculateStages">{{ busy ? '核算中…' : '执行三阶段甲烷核算' }}</button></div><div class="kpi-grid"><div><small>N₂O＋CH₄ 直接排放</small><strong>{{ fmt(directTotal) }}</strong><span>kg CO₂e</span></div><div><small>能耗＋药耗间接排放</small><strong>{{ fmt(indirectTotal) }}</strong><span>kg CO₂e</span></div><div><small>工艺单元总排放</small><strong>{{ fmt(sum('total_CO2eq')) }}</strong><span>kg CO₂e</span></div></div></article>
      <article class="panel"><h3>六区全流程排放热力图</h3><p v-if="!calculated.length" class="empty-copy">请先上传运行数据，或执行核算自动生成模拟数据。</p><div v-else class="heatmap"><div v-for="item in zoneTotals" :key="item.name" class="heat-cell" :style="{ opacity: .5 + .5 * item.value / maxZone }"><strong>{{ item.name }}</strong><b>{{ fmt(item.value) }}</b><small>kg CO₂e</small></div></div></article>
      <article class="panel"><h3>甲烷动态追踪 Sankey 图</h3><SankeyChart v-if="calculated.length" :values="zoneTotals" /><p v-else class="empty-copy">核算后显示真实工艺流向。</p></article>
      <article class="panel full-width"><h3>甲烷排放效率排行榜</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>排名</th><th>工艺区域</th><th>排放量（kg CO₂e）</th><th>占比</th><th>处理效率</th></tr></thead><tbody><tr v-for="(item, index) in ranking" :key="item.name"><td>{{ index + 1 }}</td><td>{{ item.name }}</td><td>{{ fmt(item.value) }}</td><td>{{ fmt(item.value / Math.max(sum('total_CO2eq'), 1) * 100, 1) }}%</td><td>{{ fmt(sum('处理水量(m³)') / Math.max(item.value, 1)) }} m³/kg CO₂e</td></tr></tbody></table></div></article>
    </div>
    <div v-else-if="path === 'account'" class="parity-grid">
      <article class="panel full-width"><div class="panel-heading"><h3>甲烷账户八项指标</h3><button :disabled="busy" @click="calculateStages">更新账户核算</button></div><div class="check-grid"><label v-for="tech in ['沼气发电','光伏发电','热泵技术','污泥资源化']" :key="tech"><input v-model="accountTechs" type="checkbox" :value="tech" />{{ tech }}</label></div><div class="kpi-grid four"><div v-for="metric in metricEntries" :key="metric.key"><small>{{ metric.label }}</small><strong>{{ fmt(metric.value) }}</strong></div></div></article>
      <article class="panel full-width"><h3>当月各工艺区收支明细</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>工艺区</th><th>排放流入</th><th>技术抵消</th><th>净排放</th><th>排放占比</th></tr></thead><tbody><tr v-for="item in accountRows" :key="item.name"><td>{{ item.name }}</td><td>{{ fmt(item.value) }}</td><td>{{ fmt(item.offset) }}</td><td>{{ fmt(item.net) }}</td><td>{{ fmt(item.share, 1) }}%</td></tr></tbody></table></div></article>
      <article class="panel full-width"><h3>账户排放趋势</h3><TrendChart v-if="accountTrend.length" :points="accountTrend" :height="240" /><p v-else class="empty-copy">执行账户核算后显示趋势。</p></article>
      <article class="panel"><h3>自定义公式计算器</h3><label>公式名称<input v-model="customFormula.name" /></label><label>数学表达式<input v-model="customFormula.expression" /></label><p class="field-help">支持加减乘除、括号及 sqrt、log、min、max 等白名单函数。</p><button :disabled="!customFormula.name || !customFormula.expression" @click="evaluateFormula">计算并保存公式</button><p v-if="formulaResult !== null" class="result-copy">计算结果：{{ fmt(formulaResult, 6) }}</p></article>
      <article class="panel"><h3>计算变量</h3><div class="field-grid three"><label v-for="(_, key) in formulaVariables" :key="key">{{ key }}<input v-model.number="formulaVariables[key]" type="number" /></label></div></article>
      <article class="panel full-width"><h3>公式保存与计算历史</h3><p v-if="!formulaHistory.length" class="empty-copy">尚无服务端计算历史。</p><div v-else class="table-scroll"><table class="data-table"><thead><tr><th>名称</th><th>表达式</th><th>结果</th><th>计算时间</th></tr></thead><tbody><tr v-for="(item, index) in [...formulaHistory].reverse().slice(0, 10)" :key="index"><td>{{ item.name }}</td><td><code>{{ item.expression }}</code></td><td>{{ fmt(item.result, 6) }}</td><td>{{ item.calculated_at }}</td></tr></tbody></table></div></article>
    </div>
    <div v-else-if="path === 'optimization'" class="parity-grid">
      <PeriodStudy/>
      <article class="panel full-width"><div class="panel-heading"><h3>旧版情景演示 · 未校验出水约束</h3><button :disabled="busy" @click="runOptimization">{{ busy ? '分析中…' : '运行完整优化分析' }}</button></div><p class="field-help">当前参数：曝气 {{ settings.aerationAdjust }}% · PAC {{ settings.pacAdjust }}% · 污泥回流比 {{ settings.sludgeRatio }}</p><div v-if="optimization" class="kpi-grid four"><div><small>优化前排放</small><strong>{{ fmt(optimization.parameter_optimization?.baseline_emission) }}</strong></div><div><small>优化后排放</small><strong>{{ fmt(optimization.parameter_optimization?.optimized_emission) }}</strong></div><div><small>情景减排率</small><strong>{{ fmt(optimization.scenario?.reduction_percent) }}%</strong></div><div><small>目标 10% 达成</small><strong>{{ strategies.some(item => item['达到目标']) ? '是' : '否' }}</strong></div></div><p v-else class="empty-copy">加载数据后运行原 OptimizationEngine 完整分析。</p></article>
      <article class="panel full-width"><h3>旧版策略估算 · kg CO₂e</h3><div v-if="strategies.length" class="table-scroll"><table class="data-table"><thead><tr><th>策略</th><th>优化后排放</th><th>减排量</th><th>减排率</th><th>目标达成</th></tr></thead><tbody><tr v-for="item in strategies" :key="item.name"><td>{{ item.name }}</td><td>{{ fmt(item['优化后排放_kgCO2eq']) }}</td><td>{{ fmt(item['减排量_kgCO2eq']) }}</td><td>{{ fmt(item['减排率_%']) }}%</td><td>{{ item['达到目标'] ? '已达成' : '未达成' }}</td></tr></tbody></table></div><p v-else class="empty-copy">尚无策略比较结果。</p></article>
      <article class="panel"><h3>电耗敏感性：减排率变化</h3><TrendChart v-if="sensitivityPoints.length" :points="sensitivityPoints" :height="240" color="#e7b96b" /><p v-else class="empty-copy">分析后显示敏感性曲线。</p></article>
      <article class="panel"><h3>旧版假设 · 禁止直接执行</h3><div v-for="(item, index) in optimization?.adjustments || []" :key="index" class="recommendation"><strong>{{ item['单元'] }} · {{ item['问题'] }}</strong><p>{{ item['建议'] }}</p><small>预期减排：{{ item['预期减排'] }}</small></div><ul class="measure-list"><li v-for="item in optimization?.engineering_measures || []" :key="item">{{ item }}</li></ul><p v-if="!optimization" class="empty-copy">分析后显示原模块建议。</p></article>
    </div>
    <div v-else-if="path === 'prediction'" class="parity-grid forecast-room">
      <article class="outlet-entry">
        <div class="molecule" aria-hidden="true"><i></i><i></i><i></i><i></i><b></b></div>
        <span>CH₄　/　kg CH₄ · h⁻¹</span>
        <h3>出口甲烷流率 · AI 回测</h3>
        <p>核对采样覆盖，比较预测误差与高值事件。</p>
        <button @click="$router.push('/data-ingestion#archive')">选择历史批次 <span aria-hidden="true">↗</span></button>
      </article>
      <article class="panel monthly"><h3>总排放趋势预测 · kg CO₂e</h3><div class="action-row"><button @click="loadModel">加载预训练模型</button><button :disabled="busy" @click="trainModel">训练新模型</button><label>预测时长<select v-model.number="predictionMonths"><option :value="1">1 个月</option><option :value="3">3 个月</option><option :value="6">6 个月</option><option :value="12">12 个月</option></select></label><button :disabled="busy" @click="runPrediction">{{ busy ? '处理中…' : '进行预测' }}</button></div><p class="status-line">模型状态：{{ modelStatus }} <span v-if="predictionMode">（{{ predictionMode === 'legacy_model' ? '旧版模型流程' : '持平基线' }}）</span></p><div class="range-grid"><span>历史范围：{{ historyRange.start || '未预测' }} 至 {{ historyRange.end || '—' }}</span><span>预测范围：{{ predictionRange.start || '未预测' }} 至 {{ predictionRange.end || '—' }}</span></div></article>
      <article v-if="prediction.length" class="panel"><h3>历史排放序列</h3><TrendChart :points="historicalPoints" :height="260" /></article><article v-if="prediction.length" class="panel"><h3>未来预测序列</h3><TrendChart :points="predictionPoints" :height="260" color="#e7b96b" /></article><article v-if="prediction.length" class="panel full-width"><h3>预测结果表</h3><div v-if="prediction.length" class="table-scroll prediction-table"><table class="data-table"><thead><tr><th>日期</th><th>预测排放（kg CO₂e）</th><th>下限</th><th>上限</th></tr></thead><tbody><tr v-for="row in prediction" :key="String(row['日期'] || row.ds)"><td>{{ String(row['日期'] || row.ds || '').slice(0, 10) }}</td><td>{{ fmt(row.predicted_CO2eq || row.predicted_emission || row.value) }}</td><td>{{ row.lower_bound == null ? "—" : fmt(row.lower_bound) }}</td><td>{{ row.upper_bound == null ? "—" : fmt(row.upper_bound) }}</td></tr></tbody></table></div><p v-else class="empty-copy">暂无预测记录。</p></article>
    </div>
    <div v-else-if="path === 'technology'" class="parity-grid">
      <article class="panel full-width"><h3>六种可选减排技术</h3><div class="tech-description-grid"><div v-for="tech in techOptions" :key="tech"><strong>{{ tech }}</strong><p>{{ techDescriptions[tech] }}</p></div></div></article>
      <article class="panel full-width"><h3>技术对比分析</h3><div class="check-grid six"><label v-for="tech in techOptions" :key="tech"><input v-model="selectedTechs" type="checkbox" :value="tech" />{{ tech }}</label></div><button :disabled="busy" @click="compareTech">运行技术对比分析</button><div v-if="techResult.length" class="table-scroll"><table class="data-table"><thead><tr><th v-for="column in techColumns" :key="column">{{ column }}</th></tr></thead><tbody><tr v-for="row in techResult" :key="row['技术名称']"><td v-for="column in techColumns" :key="column">{{ typeof row[column] === 'number' ? fmt(row[column]) : row[column] }}</td></tr></tbody></table></div></article>
      <article class="panel"><h3>技术适用性详情</h3><label>选择技术<select v-model="selectedTech"><option v-for="tech in techOptions" :key="tech">{{ tech }}</option></select></label><p>{{ techDescriptions[selectedTech] }}</p><dl class="tech-detail-list"><template v-for="(label, index) in techDetailLabels" :key="label"><dt>{{ label }}</dt><dd>{{ techDetails[selectedTech][index] }}</dd></template></dl></article>
      <article class="panel"><h3>甲烷抵消计算</h3><div class="field-grid"><label>沼气发电量（kWh）<input v-model.number="offsets.biogas" min="0" type="number" /></label><label>光伏发电量（kWh）<input v-model.number="offsets.solar" min="0" type="number" /></label><label>热泵节能量（kWh）<input v-model.number="offsets.heatpump" min="0" type="number" /></label><label>污泥资源化量（kgDS）<input v-model.number="offsets.sludge" min="0" type="number" /></label></div><p class="offset-total">总甲烷抵消量<strong>{{ fmt(totalOffset) }} kg CO₂e</strong></p></article>
    </div>
    <div v-else-if="path === 'factors'" class="parity-grid">
      <article class="panel full-width"><div class="panel-heading"><h3>排放因子库</h3><button @click="loadFactors">刷新因子</button></div><div class="kpi-grid"><div><small>运行模式</small><strong>{{ fallbackMode ? '回退只读' : 'SQLite 可更新' }}</strong></div><div><small>因子总数</small><strong>{{ factors.length }}</strong></div><div><small>数据来源</small><strong>数据库记录／用户输入</strong></div></div><div class="table-scroll"><table class="data-table"><thead><tr><th>类型</th><th>因子值</th><th>单位</th><th>地区</th><th>生效日期</th><th>来源</th><th>说明</th></tr></thead><tbody><tr v-for="factor in factors" :key="`${factor.factor_type}-${factor.effective_date}`"><td>{{ factor.factor_type }}</td><td>{{ factor.factor_value }}</td><td>{{ factor.unit }}</td><td>{{ factor.region }}</td><td>{{ factor.effective_date }}</td><td>{{ factor.data_source }}</td><td>{{ factor.description }}</td></tr></tbody></table></div><p class="field-help">表内为历史记录及人工输入，来源未经逐条核验。此处更新不会改动上方 IPCC 参数。</p></article>
      <article class="panel"><h3>更新排放因子</h3><label>因子类型<select v-model="factorType"><option v-for="type in ['电力','PAC','PAM','次氯酸钠','臭氧','N2O','CH4']" :key="type">{{ type }}</option></select></label><label>因子值<input v-model.number="factorValue" type="number" step="0.0001" /></label><label>生效年份<select v-model.number="factorYear"><option v-for="year in [2020,2021,2022,2023,2024,2025]" :key="year" :value="year">{{ year }}</option></select></label><button :disabled="fallbackMode || busy" @click="updateFactor">更新因子</button><p v-if="fallbackMode" class="status-line">数据库不可用，当前禁止更新。</p></article>
      <article class="panel"><h3>电力因子历史趋势</h3><TrendChart v-if="factorTrend.length" :points="factorTrend" :height="200" /><p v-else class="empty-copy">暂无电力因子历史。</p><div class="action-row"><select v-model="exportFormat" aria-label="导出格式"><option value="csv">CSV</option><option value="excel">Excel</option></select><button @click="exportFactors">导出因子数据</button></div></article>
    </div>
    <p class="status" aria-live="polite">{{ status }}</p>
  </section>
</template>

<style scoped>
.forecast-room.parity-grid{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;padding:16px;border-radius:30px;background:#f5f4ef}
.forecast-room .panel,.outlet-entry{border:0;border-radius:22px;box-shadow:none;padding:26px;min-width:0}
.outlet-entry{position:relative;overflow:hidden;isolation:isolate;background:linear-gradient(125deg,#fafaf6 5%,#dce6dd 55%,#b1c9ba);color:#1e2a2c;display:flex;flex-direction:column;align-items:start;justify-content:center;min-height:305px}
.outlet-entry>span{font:600 12px system-ui;letter-spacing:.08em;background:#ffffffa6;border-radius:22px;padding:7px 14px}
.forecast-room .outlet-entry h3{font-size:clamp(21px,1.8vw,32px);margin:23px 0 10px;color:inherit}
.forecast-room .outlet-entry p{max-width:61%;font-size:14px;line-height:1.8;margin:0 0 32px;color:inherit}
.forecast-room .outlet-entry button,.forecast-room .monthly button{background:#232630;color:white;border:0;border-radius:30px;padding:12px 18px;cursor:pointer}
.outlet-entry button span{margin-left:18px;color:#ffe178}
.forecast-room button:not(:disabled):hover{background:#425b52}
.forecast-room .monthly{background:white;color:#20232c;display:flex;flex-direction:column;justify-content:center;gap:16px}
.forecast-room .monthly h3,.forecast-room .monthly label,.forecast-room .monthly p,.monthly .range-grid span{color:#272a31}
.forecast-room .monthly .action-row{display:grid;grid-template-columns:1fr 1fr;align-items:end;gap:10px}
.monthly .action-row button:nth-child(-n+2),.monthly .range-grid span,.monthly .action-row select{background:#f3f4f1;color:#232630;border:none;border-radius:14px}
.monthly .action-row button:last-child{background:#ffdf74;color:#212328}
.molecule{position:absolute;z-index:-1;width:42%;aspect-ratio:1;right:-3%;bottom:6%;transform:rotate(-14deg);filter:drop-shadow(10px 25px 15px #30473442)}
.molecule b,.molecule i{position:absolute;width:32%;aspect-ratio:1;border-radius:50%;background:radial-gradient(circle at 27% 20%,white 2%,#f8f8f0 18%,#b9c5c2 59%,#86948e 75%,#eff7f5 91%);box-shadow:inset -3px -5px 8px #fff8}
.molecule b{width:55%;top:22%;left:21%;background:radial-gradient(circle at 29% 19%,#97b3a0,#36504d 25%,#162628 59%,#465956 78%,#a7c1ba)}
.molecule i:first-child{left:27%;top:0}
.molecule i:nth-child(2){right:0;top:35%;width:36%}
.molecule i:nth-child(3){left:1%;top:47%;z-index:1;width:37%}
.molecule i:nth-child(4){left:48%;top:65%;z-index:1;width:29%}
@media(max-width:1100px){.forecast-room.parity-grid{grid-template-columns:1fr}.molecule{max-width:235px}}
@media(max-width:580px){.forecast-room.parity-grid{padding:6px}.forecast-room .panel,.outlet-entry{padding:16px}.molecule{bottom:3%;width:38%}}
</style>
