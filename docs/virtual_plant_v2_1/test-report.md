# 测试报告

## 基线

- V1 后端：16 passed，1 个 Starlette/httpx 弃用警告。
- V1 Playwright：12 passed。
- V1 生产构建通过，保留主包大于 500 kB 警告。

## V2.1 验证

| 项目 | 命令 | 结果 |
|---|---|---|
| 后端全部测试 | `python -m pytest -q` | 25 passed，1 个弃用警告 |
| 前端类型与生产构建 | `cd frontend && npm run build` | 通过；保留大 chunk 警告 |
| 全部浏览器回归 | `cd frontend && npm run test:e2e` | 13 passed |

后端覆盖中文 CSV、GB18030、XLSX 多 Sheet／双层表头、长宽表、受控单位、时区、缺失、重复、倒序、越界、质量码、甲烷对齐、排放前置条件、回放控制、DEMO 隔离、只读 422、安全和删除。

新增 V2.1 浏览器测试真实走完十步向导，并核对：

- 映射保存、列表、复用与重新核对；质量 B、缺失字段和甲烷排放禁止；
- 90 条标准化记录与 10 个时间戳；
- 单步、索引跳转、实际上传时间、实测对齐差与 KPI；
- 厌氧池 4.20 mg/L 在详情、3D 风险色、趋势和告警中一致；
- DO 缺测显示“无记录”，未提供 COD 显示“无测点”；
- 无设备编辑器，切回 DEMO 后场景恢复；
- 16 个 Canvas 对象标签与路由 `1→0→1` Canvas 生命周期回归；
- 页面无严重控制台错误、无 404、1366 下无横向页面溢出。

## 截图

- [数据向导 1366](screenshots/data-ingestion-1366.png)
- [质量报告 1366](screenshots/quality-report-1366.png)
- [UPLOADED 回放与异常 1920](screenshots/uploaded-replay-1920.png)
- [无测点／无记录 1366](screenshots/uploaded-missing-1366.png)

截图由 Playwright 实际浏览器生成，并已逐张查看；不是设计稿。

## 非阻断既有问题

全局路由巡检时，非虚拟水厂旧接口仍可能出现 `ValueError: Out of range float values are not JSON compliant: nan`，但 13 项 Playwright 断言全部通过。这是 V1 已记录问题，不计为 V2.1 数据管线成果。

`npm` 基线报告 9 个依赖漏洞（5 moderate、4 high）；本轮未为消除告警而强制升级并破坏既有基线。生产构建仍有主包大于 500 kB 警告。

本轮没有真实水厂数据，不能据此证明真实校准、现场精度或 LIVE 稳定性。
