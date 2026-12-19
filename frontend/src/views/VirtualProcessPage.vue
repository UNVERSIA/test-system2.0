<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import PointBook from "../components/virtual-plant/PointBook.vue";
import ProcessEditor from "../components/virtual-plant/ProcessEditor.vue";
import { useVirtualPlantStore } from "../stores/virtualPlant";
const store = useVirtualPlantStore();
onMounted(async () => { try { await store.initialize(); store.startPolling(); } catch { /* 保留页面错误提示 */ } });
onUnmounted(() => store.stopPolling());
</script>
<template>
  <section class="vp-process-page editor-page">
    <header><div><span class="section-kicker">2D PROCESS EDITOR · {{ store.state?.data_mode }}</span><h2>2D水厂工艺流程仿真</h2></div><div class="process-actions"><PointBook v-if="store.state" /><button :disabled="store.state?.running" @click="store.start">启动</button><button :disabled="!store.state?.running" @click="store.pause">暂停</button><button :disabled="store.state?.running" @click="store.step(1)">单步</button><button @click="store.reset">重置</button></div></header>
    <ProcessEditor v-if="store.config && store.state" />
    <div v-else class="vp-fatal-error"><strong>{{ store.loading ? '正在装载二维工艺画布…' : '二维工艺画布暂时无法加载' }}</strong><p>{{ store.error }}</p><button v-if="!store.loading" @click="store.initialize(true)">重新连接</button></div>
  </section>
</template>
