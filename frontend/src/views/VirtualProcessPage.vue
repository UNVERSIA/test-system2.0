<script setup lang="ts">
import ProcessMonitor from "../components/virtual-plant/ProcessMonitor.vue";
import {useRoute} from "vue-router"
import { onMounted, onUnmounted } from "vue";
import PointBook from "../components/virtual-plant/PointBook.vue";
import ProcessEditor from "../components/virtual-plant/ProcessEditor.vue";
import { useVirtualPlantStore } from "../stores/virtualPlant";
const route=useRoute()
const store = useVirtualPlantStore();
onMounted(async () => { try { await store.initialize(); store.startPolling(); } catch { /* 保留页面错误提示 */ } });
onUnmounted(() => store.stopPolling());
</script>
<template>
  <section class="vp-process-page editor-page" :class="{monitoring:route.query.view==='monitor'}">
    <header><div><span class="section-kicker">{{ store.state?.data_mode==='DEMO'?'示范仿真':'数据回放' }}　/　{{store.state?.timestamp||('T + '+(store.state?.simulation_minute??0)+' min')}}</span><h2>{{route.query.view==='monitor'?'工艺运行总览':'水厂工艺流程仿真'}}</h2></div><div class="process-actions"><button class="view-toggle" @click="$router.replace(route.query.view==='monitor'?'/process':'/process?view=monitor')">{{route.query.view==='monitor'?'流程编辑':'运行总览'}}</button><b v-if="route.query.view==='monitor'" class="run-state">{{store.state?.running?'运行中':'已暂停'}}</b><PointBook v-if="store.state" /><button :disabled="store.state?.running" @click="store.start">启动</button><button :disabled="!store.state?.running" @click="store.pause">暂停</button><button :disabled="store.state?.running" @click="store.step(1)">单步</button><button @click="store.reset">重置</button></div></header>
    <template v-if="store.config && store.state">
      <ProcessMonitor v-if="route.query.view==='monitor'"/>
      <ProcessEditor v-else/>
    </template>
    <div v-else class="vp-fatal-error"><strong>{{ store.loading ? '正在装载二维工艺画布…' : '二维工艺画布暂时无法加载' }}</strong><p>{{ store.error }}</p><button v-if="!store.loading" @click="store.initialize(true)">重新连接</button></div>
  </section>
</template>
<style scoped>
.process-actions .view-toggle{background:#087775;color:#fff;border:0}
.editor-page>header,.process-actions{flex-wrap:wrap;gap:8px}
.monitoring{min-height:100dvh!important;padding:0 14px 14px;background:#edf2f6}
.monitoring>header{background:white;margin:0 -14px 14px;padding:12px 20px;box-shadow:0 2px 7px #143d5212}
.monitoring h2{font-size:19px}
.monitoring .process-actions{align-items:center}
.monitoring .process-actions :deep(button:not(.view-toggle)){border:1px solid #cbdde3;background:white;color:#204555}
.monitoring .process-actions :deep(button:disabled){opacity:.45}
.monitoring .process-actions :deep(button){height:35px;border-radius:7px;font-size:13px}
.run-state{font-size:13px;padding:0 10px;color:#285964}
</style>
