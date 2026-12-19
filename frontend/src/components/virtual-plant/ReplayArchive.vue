<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import BatchGas from "./BatchGas.vue";
import { api } from "../../api";
import { useVirtualPlantStore } from "../../stores/virtualPlant";

type Batch = {
  import_id: string; site: string; original_filename: string; imported_at: string;
  source_classification: string; audit_grade: string; record_count: number | null;
  first_sample: string | null; last_sample: string | null; revision: string | null;
  bookmark: { timestamp: string; start: string; end: string } | null;
};
defineProps<{ disabled: boolean }>();
const router = useRouter();
const plant = useVirtualPlantStore();
const batches = ref<Batch[]>([]);
const analysis = ref<Batch|null>(null);
const site = ref("");
const keyword = ref("");
const pending = ref(false);
const error = ref("");
const unreadable = ref(0);
const sites = computed(() => [...new Set(batches.value.map(item => item.site))].sort());
const matches = computed(() => batches.value.filter(item =>
  (!site.value || item.site === site.value) &&
  [item.original_filename, item.import_id].join(" ").toLowerCase().includes(keyword.value.toLowerCase())));
const base = "/virtual-plant/ingestion";
function time(value: string) {
  return new Date(value).toLocaleString("zh-CN", { hour12: false });
}
async function refresh() {
  pending.value = true;
  error.value = "";
  try {
    const { data } = await api.get(base + "/archive");
    batches.value = data.items;
    unreadable.value = data.unreadable;
    if (!sites.value.includes(site.value)) site.value = "";
  } catch { error.value = "历史批次暂不可用，请刷新重试"; }
  finally { pending.value = false; }
}
async function openBatch(batch: Batch, resume: boolean) {
  pending.value = true;
  error.value = "";
  try {
    await api.post(base + "/replay/sessions", { import_id: batch.import_id, resume });
    await plant.initialize(true);
    await router.push("/3d");
  } catch (reason: any) {
    error.value = reason.response?.data?.detail || "打开失败，请检查批次文件";
  } finally { pending.value = false; }
}
onMounted(async () => {
  await refresh();
  if (router.currentRoute.value.hash === "#archive") document.getElementById("archive")?.scrollIntoView();
});
</script>

<template>
  <section id="archive" class="archive" aria-label="历史批次">
    <header><h3>历史批次 · {{ matches.length }}</h3>
      <button type="button" :disabled="disabled || pending" @click="refresh">刷新</button>
    </header>
    <div v-if="batches.length" class="filters">
      <select v-model="site" aria-label="筛选厂站">
        <option value="">全部厂站</option>
        <option v-for="name in sites" :key="name" :value="name">{{ name }}</option>
      </select>
      <input v-model.trim="keyword" type="search" aria-label="查找历史批次" placeholder="文件名或批次号" />
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="unreadable" role="alert">{{ unreadable }} 份清单无法读取，请检查本地归档。</p>
    <small v-if="!pending && !matches.length">{{ batches.length ? "未找到匹配项" : "完成标准化的批次将显示在这里。" }}</small>
    <div class="batches">
      <article v-for="batch in matches" :key="batch.import_id">
        <div>
          <strong>{{ batch.site }} · {{ batch.original_filename }}</strong>
          <small>{{ batch.source_classification === "DEIDENTIFIED_DEMO" ? "合成样例" : "未核实上传" }} · 质量 {{ batch.audit_grade }} · {{ batch.record_count ?? "未知" }} 条 · {{ batch.import_id.slice(0,8) }}</small>
          <small v-if="batch.first_sample && batch.last_sample">{{ time(batch.first_sample) }} 至 {{ time(batch.last_sample) }}</small>
          <small>导入于 {{ time(batch.imported_at) }}</small>
          <small v-if="batch.bookmark">上次查看 {{ time(batch.bookmark.timestamp) }}</small>
          <small v-if="!batch.revision">旧批次未记录衍生文件校验值，重新导入后可保存进度。</small>
        </div>
        <div class="actions">
          <button v-if="batch.revision" :disabled="pending || disabled" @click="analysis=batch">甲烷核算与回测</button>
          <button v-if="batch.bookmark" class="ingestion-primary" :disabled="pending || disabled" @click="openBatch(batch,true)">继续回放</button>
          <button :disabled="pending || disabled" @click="openBatch(batch,false)">从头回放</button>
        </div>
      </article>
    </div>
    <BatchGas v-if="analysis" :batch="analysis" @close="analysis=null" />
  </section>
</template>

<style scoped>
.archive { margin-top:18px; padding-top:14px; border-top:1px solid #93aebe66; }
.archive header, .filters, article, .actions { display:flex; align-items:center; gap:10px; flex-wrap:wrap; justify-content:space-between; }
.archive h3 { margin:0; font-size:16px; }
.filters { margin:10px 0; }
.filters input { flex:1; }
.archive :is(input,select,button) { min-width:0; max-width:100%; padding:7px 10px; border:1px solid #93aebe99; border-radius:7px; }
.batches { max-height:320px; overflow:auto; }
article { padding:12px 4px; border-bottom:1px solid #93aebe55; font-size:13px; overflow-wrap:anywhere; }
small { display:block; margin-top:5px; font-size:12px; }
[role=alert] { color:#c04c29; }
#archive{background:#f5f4ef;border:none;border-radius:22px;padding:18px;color:#24262e}
#archive h3{font-size:19px;color:inherit}
#archive :is(input,select,button){border-radius:18px;border:0;background:#fff;color:#222631;padding:10px 14px}
#archive article{background:white;padding:16px;margin:8px 0;border:0;border-radius:18px}
#archive article strong{color:#23252f}
#archive article small{color:#545c62}
#archive .actions button{background:#eff2ed}
#archive .actions button:first-child{background:#242732;color:white}
#archive button:hover:not(:disabled){background:#ffe27d;color:#222631}
</style>
