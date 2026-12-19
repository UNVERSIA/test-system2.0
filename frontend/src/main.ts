import { createApp, defineAsyncComponent, defineComponent, h } from "vue";
import { createPinia } from "pinia";
import { createRouter, createWebHistory } from "vue-router";
import App from "./AccessGate.vue";
import "./style.css";
import "./virtual-plant.css";
import "./data-ingestion.css";
import "./migration.css";
import "./studio.css";

const pages = [
  ["3D水厂仿真", "3d"],
  ["工艺流程仿真", "process"],
  ["数据接入", "data-ingestion"],
  ["甲烷足迹追踪", "footprint"],
  ["甲烷账户管理", "account"],
  ["优化与决策", "optimization"],
  ["甲烷排放预测", "prediction"],
  ["减排技术分析", "technology"],
  ["因子库管理", "factors"],
  ["数字人助手", "assistant"],
  ["AI实验室·污水处理闯关", "game"],
];
// Resolve navigation immediately, load heavy views only when RouterView is mounted.
function view(loader: Parameters<typeof defineAsyncComponent>[0]) {
  const page = defineAsyncComponent(loader);
  return defineComponent({ setup: () => () => h(page) });
}
const views: Record<string, ReturnType<typeof view>> = {
  "3d": view(() => import("./views/VirtualPlantPage.vue")),
  process: view(() => import("./views/VirtualProcessPage.vue")),
  "data-ingestion": view(() => import("./views/DataIngestionPage.vue")),
  assistant: view(() => import("./views/AssistantPage.vue")),
  game: view(() => import("./views/GamePage.vue")),
};
const parity = view(() => import("./views/ParityPage.vue"));
const router = createRouter({
  history: createWebHistory(),
  routes: pages.map(([title, path]) => ({
    path: `/${path}`,
    component: views[path] ?? parity,
    meta: { title, path },
  })),
});
router.addRoute({ path: "/", redirect: "/3d" });
createApp(App).use(createPinia()).use(router).mount("#app");
