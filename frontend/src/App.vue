<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api } from "./api";
import WanziFloatingAssistant from "./components/wanzi/WanziFloatingAssistant.vue";
import { useVirtualPlantStore } from "./stores/virtualPlant";
import { useAppDataStore } from "./stores/appData";
import { useSettingsStore } from "./stores/settings";
import { useWanziStore } from "./stores/wanzi";
const route = useRoute();
const router = useRouter();
const dataFile = ref<File | null>(null);
const settingsOpen = ref(false);
const uploadStatus = ref("");
const apiOnline = ref(false);
const tensorflowAvailable = ref(false);
const cozeConfigured = ref(false);
const settingsBusy = ref(false);
const plant = useVirtualPlantStore();
const appData = useAppDataStore();
const settings = useSettingsStore();
const wanzi = useWanziStore();
const dataSource = computed(() => appData.dataSource);
const isVirtualPlant = computed(
  () => route.path === "/3d" || route.path === "/process",
);
const plantClock = computed(() => {
  if (plant.state?.data_mode === "UPLOADED" && plant.state.timestamp) {
    return new Date(plant.state.timestamp).toLocaleTimeString("zh-CN", { hour12: false });
  }
  const minute = plant.state?.simulation_minute || 0;
  return `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
});
const pages = [
  { title: "3D水厂仿真", path: "/3d", glyph: "01" },
  { title: "工艺流程仿真", path: "/process", glyph: "02" },
  { title: "数据接入", path: "/data-ingestion", glyph: "03" },
  { title: "甲烷足迹追踪", path: "/footprint", glyph: "04" },
  { title: "甲烷账户管理", path: "/account", glyph: "05" },
  { title: "优化与决策", path: "/optimization", glyph: "06" },
  { title: "甲烷排放预测", path: "/prediction", glyph: "07" },
  { title: "减排技术分析", path: "/technology", glyph: "08" },
  { title: "因子库管理", path: "/factors", glyph: "09" },
  { title: "数字人助手", path: "/assistant", glyph: "10" },
  { title: "AI实验室·污水处理闯关", path: "/game", glyph: "11" },
];
const currentPage = computed(
  () => pages.find((page) => page.path === route.path)?.title || "3D水厂仿真",
);
const apiLabel = computed(() => (apiOnline.value ? "已连接" : "未连接"));
const tfLabel = computed(() =>
  tensorflowAvailable.value ? "可用" : "备用模式",
);
const cozeLabel = computed(() => (cozeConfigured.value ? "已配置" : "未配置"));
async function checkHealth() {
  try {
    const r = await api.get("/health");
    apiOnline.value = true;
    tensorflowAvailable.value = Boolean(r.data.tensorflow_available);
    cozeConfigured.value = Boolean(r.data.coze_configured);
  } catch {
    apiOnline.value = false;
  }
}
async function upload() {
  if (!dataFile.value) return;
  uploadStatus.value = "正在识别数据格式…";
  try {
    const r = await appData.upload(dataFile.value);
    uploadStatus.value = r.conversion_info || "数据加载成功";
  } catch {
    uploadStatus.value = "数据加载错误，请检查 Excel 格式或后端服务";
  }
}
async function simulate() {
  try {
    await appData.simulate();
    uploadStatus.value = "模拟数据生成完成";
  } catch {
    uploadStatus.value = "模拟数据生成失败，请检查 FastAPI 服务";
  }
}
async function updateElectricityFactor() {
  settingsBusy.value = true;
  try {
    const response = await api.post("/factors/refresh-electricity");
    settings.status = response.data.message;
  } catch (error: any) {
    settings.status = error?.response?.data?.detail || "电力因子更新失败";
  } finally { settingsBusy.value = false; }
}
async function resetFactors() {
  if (!window.confirm("确定将全部甲烷因子恢复为原模块默认值吗？此操作会覆盖手动更新。")) return;
  settingsBusy.value = true;
  try {
    await api.post("/factors/reset");
    settings.status = "因子数据库已恢复为原模块默认值";
  } catch (error: any) {
    settings.status = error?.response?.data?.detail || "因子数据库重置失败";
  } finally { settingsBusy.value = false; }
}
async function testCoze() {
  settingsBusy.value = true;
  try { settings.status = (await api.post("/chat/test")).data.message; }
  catch { settings.status = "Coze 连接测试失败"; }
  finally { settingsBusy.value = false; }
}
async function clearAssistant() {
  if (!window.confirm("确定清空当前对话吗？")) return;
  await wanzi.clearHistory();
  settings.status = "当前对话已清空";
}
function exportAssistant() {
  const blob = new Blob([JSON.stringify({ assistant: "烷仔", messages: wanzi.messages }, null, 2)], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url; anchor.download = "烷仔历史对话.json"; anchor.click(); URL.revokeObjectURL(url);
  settings.status = "历史对话已导出";
}
onMounted(checkHealth);
const icons=[
"M12 2 2 7v10l10 5 10-5V7L12 2M2 7l10 5 10-5M12 12v10",
"M9 2h6v6H9zM2 16h6v6H2zM16 16h6v6h-6zM12 8v4M5 16v-4h14v4",
"M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0",
"M12 2Q5 10 5 14a7 7 0 0 0 14 0Q19 10 12 2M9 14q0 3 3 3",
"M4 3h16v18H4zM8 8h8M8 12h8M8 16h4",
"M3 6h5m4 0h9M3 17h11m4 0h3M8 4h4v4H8zM14 15h4v4h-4z",
"M2 18l7-8 4 4 8-10M15 4h6v6",
"M4 20V9M12 20V4M20 20v-7",
"M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
"M3 6h18v13H9l-5 3V6M8 11v2m8-2v2M12 6V2",
"M8 2h8M10 2v7L4 20q-1 2 2 2h12q3 0 2-2L14 9V2M8 14h8"]
</script>
<template>
  <div class="app-shell" :class="{studio: route.path === '/3d' || (route.path === '/process' && route.query.view==='monitor')}">
    <aside class="main-sidebar">
      <div class="brand-mark">
        <span class="brand-dot" />
        <div>
          <strong>寻清问碳</strong><small>污水处理智能监控与虚拟仿真</small>
        </div>
      </div>
      <div class="sidebar-section-title">系统导航</div>
      <button class="settings-toggle" title="数据输入与设置" aria-label="数据输入与设置" @click="settingsOpen = true">数据输入与设置</button>
      <nav class="main-nav" aria-label="系统导航">
        <button
          v-for="page in pages"
          :key="page.path"
          class="nav-item" :title="page.title"
          :class="{ active: route.path === page.path }"
          @click="router.push(page.path)"
        >
          <svg class="module-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path :d="icons[Number(page.glyph)-1]"/></svg><span>{{ page.title }}</span>
        </button>
      </nav>
      <div class="sidebar-foot"><span class="pulse-dot" />实时监控工作台</div>
    </aside>
    <div class="app-body">
      <header class="topbar" :class="{ 'virtual-plant-topbar': isVirtualPlant }">
        <div>
          <span class="eyebrow">污水处理厂 · 数字孪生监控平台</span>
          <h1>污水处理甲烷监测调控与智慧科普系统</h1>
        </div>
        <div class="topbar-status">
          <div class="status-item current-page">
            当前页面 <b>{{ currentPage }}</b>
          </div>
          <div class="status-item">
            <span class="status-light" :class="{ good: apiOnline }" />FastAPI
            <b>{{ apiLabel }}</b>
          </div>
          <template v-if="isVirtualPlant">
            <div class="status-item">
              仿真时间 <b>{{ plantClock }}</b>
            </div>
            <div class="status-item">
              状态 <b>{{ plant.state?.running ? "运行中" : "已暂停" }}</b>
            </div>
            <div class="status-item">
              告警
              <b :class="{ 'alarm-text': plant.state?.alarms.length }">{{
                plant.state?.alarms.length || 0
              }}</b>
            </div>
          </template>
          <template v-else
            ><div class="status-item">
              TensorFlow <b>{{ tfLabel }}</b>
            </div>
            <div class="status-item">
              Coze <b>{{ cozeLabel }}</b>
            </div>
            <div v-if="route.path!=='/assistant'" class="status-item source">
              数据源 <b>{{ dataSource }}</b>
            </div>
          </template>
        </div>
      </header>
      <div
        class="workspace"
        :class="{ 'virtual-plant-workspace': isVirtualPlant }"
      >
        <div v-if="settingsOpen" class="settings-backdrop" @click.self="settingsOpen = false"></div>
        <section v-if="settingsOpen" class="settings-drawer" @keydown.esc="settingsOpen = false">
          <div class="drawer-heading">
            <div>
              <span class="section-kicker">全局设置</span>
              <h2>数据输入与设置</h2>
            </div>
            <button class="drawer-close" aria-label="关闭设置" @click="settingsOpen = false">×</button>
            <span class="connection-badge" :class="{ online: apiOnline }">{{
              apiLabel
            }}</span>
          </div>
          <label class="file-control"
            >上传运行数据（Excel）<input
              type="file"
              accept=".xlsx"
              @change="
                dataFile =
                  ($event.target as HTMLInputElement).files?.[0] || null;
                upload();
              "
            /><span>{{ dataFile?.name || "选择 .xlsx 文件" }}</span></label
          >
          <p v-if="uploadStatus || appData.conversionInfo" class="drawer-status">{{ uploadStatus || appData.conversionInfo }}</p>
          <label v-if="appData.hasData">核算月份
            <select :value="appData.selectedMonth" @change="appData.selectMonth(($event.target as HTMLSelectElement).value)">
              <option>全部数据</option><option v-for="month in appData.availableMonths" :key="month">{{ month }}</option>
            </select>
          </label>
          <div class="setting-group">
            <h3>工艺优化模拟</h3>
            <label>曝气时间调整（%）<output>{{ settings.aerationAdjust }}</output><input v-model.number="settings.aerationAdjust" type="range" min="-30" max="30" /></label>
            <label>PAC投加量调整（%）<output>{{ settings.pacAdjust }}</output><input v-model.number="settings.pacAdjust" type="range" min="-20" max="20" /></label>
            <label>污泥回流比<output>{{ settings.sludgeRatio.toFixed(2) }}</output><input v-model.number="settings.sludgeRatio" type="range" min="0.3" max="0.8" step="0.05" /></label>
            <button class="secondary-action" @click="settings.applyProcessAdjustments">应用工艺调整</button>
          </div>
          <div class="setting-group">
            <h3>动态效果设置</h3>
            <label class="check-row"><input v-model="settings.flowEnabled" type="checkbox" />启用动态水流效果</label>
            <label>水流速度<output>{{ settings.flowSpeed }}</output><input v-model.number="settings.flowSpeed" type="range" min="1000" max="20000" step="1000" /></label>
          </div>
          <div class="setting-group">
            <h3>高级功能设置</h3>
            <button class="secondary-action" :disabled="settingsBusy" @click="updateElectricityFactor">更新电力排放因子</button>
            <button class="secondary-action" :disabled="appData.busy" @click="simulate">生成模拟数据</button>
            <button class="secondary-action" :disabled="settingsBusy" @click="resetFactors">重置甲烷因子数据库</button>
          </div>
          <div class="setting-group">
            <h3>数字人设置</h3>
            <button class="secondary-action" :disabled="settingsBusy" @click="testCoze">测试 Coze 连接</button>
            <button class="secondary-action" :disabled="!wanzi.messages.length" @click="clearAssistant">清空当前对话</button>
            <button class="secondary-action" :disabled="!wanzi.messages.length" @click="exportAssistant">导出历史对话</button>
          </div>
          <p v-if="settings.status" class="drawer-status" aria-live="polite">{{ settings.status }}</p>
        </section>
        <main
          class="content-area"
          :class="{ 'virtual-plant-content': isVirtualPlant }"
        >
          <div v-if="!isVirtualPlant" class="breadcrumb">
            <span>系统工作台</span><i>/</i><strong>{{ currentPage }}</strong>
          </div>
          <RouterView />
        </main>
      </div>
    </div>
    <WanziFloatingAssistant />
  </div>
</template>
