import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { api } from "../api";

export const useAppDataStore = defineStore("app-data", () => {
  const records = ref<Record<string, any>[]>([]);
  const calculated = ref<Record<string, any>[]>([]);
  const monthlyRecords = ref<Record<string, any>[]>([]);
  const allRecords = ref<Record<string, any>[]>([]);
  const selectedMonth = ref("全部数据");
  const availableMonths = computed(() => [...new Set(allRecords.value.map(record => String(record["日期"] || "").slice(0, 7)).filter(Boolean))].sort());
  const dataSource = ref("尚未加载数据");
  const conversionInfo = ref("");
  const busy = ref(false);
  const error = ref("");
  const hasData = computed(() => records.value.length > 0);

  function setData(next: Record<string, any>[], source: string, monthly: Record<string, any>[] = []) {
    allRecords.value = next;
    records.value = next;
    selectedMonth.value = "全部数据";
    monthlyRecords.value = monthly;
    calculated.value = [];
    dataSource.value = source;
    error.value = "";
  }

  function selectMonth(month: string) {
    selectedMonth.value = month;
    records.value = month === "全部数据" ? allRecords.value : allRecords.value.filter(record => String(record["日期"] || "").startsWith(month));
    calculated.value = [];
  }

  async function upload(file: File) {
    busy.value = true;
    error.value = "";
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await api.post("/data/upload", form);
      setData(response.data.records || [], `Excel：${response.data.rows} 条记录`);
      conversionInfo.value = response.data.conversion_info || "数据加载成功";
      return response.data;
    } catch (err: any) {
      error.value = err?.response?.data?.detail || "数据加载错误，请检查 Excel 格式或后端服务";
      throw err;
    } finally {
      busy.value = false;
    }
  }

  async function simulate() {
    busy.value = true;
    error.value = "";
    try {
      const response = await api.post("/data/simulate");
      setData(response.data.records || [], `模拟数据：${response.data.records?.length || 0} 条记录`, response.data.monthly_records || []);
      conversionInfo.value = "模拟数据生成完成";
      return response.data;
    } catch (err: any) {
      error.value = err?.response?.data?.detail || "模拟数据生成失败，请检查 FastAPI 服务";
      throw err;
    } finally {
      busy.value = false;
    }
  }

  async function calculate() {
    if (!hasData.value) return [];
    const response = await api.post("/carbon/unit", { records: records.value });
    calculated.value = response.data.records || [];
    return calculated.value;
  }

  return { records, allRecords, calculated, monthlyRecords, selectedMonth, availableMonths, dataSource, conversionInfo, busy, error, hasData, setData, selectMonth, upload, simulate, calculate };
});
