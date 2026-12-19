import { createApp } from "vue";
import { createPinia } from "pinia";
import { createRouter, createWebHistory } from "vue-router";
import App from "./AccessGate.vue";
import VirtualPlantPage from "./views/VirtualPlantPage.vue";
import VirtualProcessPage from "./views/VirtualProcessPage.vue";
import DataIngestionPage from "./views/DataIngestionPage.vue";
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
const router = createRouter({
  history: createWebHistory(),
  routes: pages.map(([title, path]) => ({
    path: `/${path}`,
    component:
      path === "3d"
        ? VirtualPlantPage
        : path === "process"
          ? VirtualProcessPage
          : path === "data-ingestion"
            ? DataIngestionPage
            : path === "assistant"
              ? () => import("./views/AssistantPage.vue")
              : path === "game"
                ? () => import("./views/GamePage.vue")
                : () => import("./views/ParityPage.vue"),
    meta: { title, path },
  })),
});
router.addRoute({ path: "/", redirect: "/3d" });
createApp(App).use(createPinia()).use(router).mount("#app");
