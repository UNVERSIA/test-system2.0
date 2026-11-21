# 虚拟水厂 V2.1：数据接入准备与离线回放

## 状态声明

- `NO_REAL_DATA_AVAILABLE`：本轮仓库没有真实水厂时序数据。
- `data/demo/` 中的 CSV 是**脱敏合成样例**，不对应任何实际水厂。
- 已完成的是 CSV/XLSX 接入、映射、单位与时间审计、质量报告、TDLAS/SCADA 对齐和 UPLOADED 只读回放的工程闭环。
- **未完成真实水厂校准，未接入 LIVE，不声称数据或公式已达到 `verified`。**

V2.1 保留 V1 的 Vue 3、FastAPI、Three.js、16 个工艺单元、18 条连接及 DEMO 场景，不重做 3D，不新增预测或动力学模型。

## 快速启动

```bash
python -m pip install -r backend/requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --app-dir backend
```

```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

- 数据接入：`http://127.0.0.1:5173/data-ingestion`
- 3D 工作台：`http://127.0.0.1:5173/3d`
- 2D 工艺状态：`http://127.0.0.1:5173/process`

## 十步操作闭环

1. 上传 CSV/XLSX；最大 25 MiB。
2. 选择 Sheet 与单层／双层表头，检查原始预览。
3. 确认脱敏水厂拓扑配置。
4. 确认每列的标准指标、工艺单元、设备和原单位。
5. 保存映射并预览集中单位转换。
6. 明确时间戳列与原始时区，执行质量审计。
7. 查看质量等级、甲烷对齐与排放计算前置条件。
8. 查看缺失、重复、越界、突变、质量码和隔离记录。
9. 导出标准化 JSON/CSV 与 JSON/Markdown/HTML 报告。
10. 创建 UPLOADED 会话，在 3D/2D、指标、趋势、设备和事件中回放。

随附主样例已验证：90 条标准化记录、10 个回放时间戳、0 条隔离、质量等级 B。DO 缺测保持空值；甲烷质量排放计算为禁止。

## 文档导航

- [架构与状态边界](architecture.md)
- [数据目录、模板与导入格式](data-guide.md)
- [字段字典](field-dictionary.md)
- [单位字典](unit-dictionary.md)
- [质量规则](quality-rules.md)
- [TDLAS/SCADA 对齐](tdlas-scada-alignment.md)
- [离线回放](offline-replay.md)
- [隐私与安全](privacy-security.md)
- [API](api.md)
- [测试报告与截图](test-report.md)
- [已知限制](known-limitations.md)
- [真实数据到达操作手册](real-data-runbook.md)

## 验证命令

```bash
python -m pytest -q
cd frontend
npm run build
npm run test:e2e
```

Playwright 会启动 FastAPI 与 Vite，并使用配置中的本机 Chrome。运行数据目录默认不进入 Git。
