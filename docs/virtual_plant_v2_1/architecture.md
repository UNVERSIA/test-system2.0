# 架构与状态边界

## 数据流

```text
CSV/XLSX
  → 隔离保存、SHA-256、文件结构校验
  → Sheet/表头/长宽表识别
  → 人工确认字段映射与单位
  → 明确时区并转换 UTC
  → 标准化长表 + 隔离记录 + 转换记录
  → 质量审计 + TDLAS/SCADA 最近邻对齐
  → JSON/CSV + JSON/Markdown/HTML 报告
  → ReplayEngine
  → 统一 PlantState / HistoryPoint
  → 3D、2D、KPI、趋势、设备、甲烷风险、告警与事件
```

## 后端边界

- `backend/app/data_ingestion/`：读取、映射、单位、时间戳、质量、对齐、溯源和路由。
- `backend/app/simulation/replay.py`：只从标准化记录重建 UPLOADED 状态。
- `backend/app/simulation/engine.py`：保留 V1 DEMO 仿真。
- `backend/app/simulation/service.py`：`VirtualPlantService` 统一 API 入口，但 DEMO 与 UPLOADED 引擎严格分离。
- UPLOADED 不读取 DEMO 初值，不执行场景传播、设备能耗或 DO 演示关系。

## 前端边界

- `DataIngestionPage.vue`：十步接入向导。
- `stores/virtualPlant.ts`：统一 Pinia 状态与回放动作。
- `VirtualPlantPage.vue`、`VirtualProcessPage.vue`：共享后端状态。
- `UnitTrendChart.vue`：空值分段，不把缺测连接成虚构趋势。
- `VirtualPlantScene.vue`：`unknown` 灰色；液位为空时隐藏水面。
- UPLOADED 不显示场景选择和设备编辑器；场景、设备、DEMO 快照写入 API 返回 422。

## 标准记录粒度

每条记录包含 UTC 时间、工艺单元、标准指标、数值或状态、标准单位、质量码、原始值和源行号；可带设备、测点位置、室内外与通风条件。原始文件不被覆盖。

## 部署边界

当前回放会话保存在单进程内存中，不是多用户持久化平台。进程重启后需从已保存的标准化导入重新创建会话；多 worker 之间不共享当前会话。
