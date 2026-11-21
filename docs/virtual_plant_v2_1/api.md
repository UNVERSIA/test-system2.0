# V2.1 API 摘要

统一前缀：`/api/virtual-plant/ingestion`。交互 schema 以 FastAPI `/docs` 为准。

## 导入与审计

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/upload` | multipart `file`；返回清单与 SHA-256 |
| GET | `/imports/{import_id}` | 读取清单 |
| GET | `/imports/{import_id}/sheets` | Sheet 列表 |
| POST | `/preview` | Sheet、表头层数与原始行预览 |
| POST | `/detect` | 长宽表、时间列和映射建议 |
| POST | `/mapping` | 校验并保存映射、时区与可复用名称 |
| GET | `/mappings` | 列出已保存、可复用的映射名称 |
| GET | `/mappings/{mapping_name}?import_id=...` | 读取映射并绑定到当前导入；载入后仍需逐列核对 |
| POST | `/units/preview` | 集中单位转换预览 |
| POST | `/audit` | 质量审计；可设 `max_alignment_seconds` |
| GET | `/imports/{import_id}/audit?fmt=json|md|html` | 审计报告 |
| POST | `/standardize` | 确认标准化 JSON/CSV |
| DELETE | `/imports/{import_id}` | 删除导入并关闭其活动回放 |

典型识别／映射请求：

```json
{
  "import_id": "opaque-id",
  "sheet_name": "运行数据",
  "header_rows": 1,
  "timestamp_column": "时间戳",
  "timezone": "Asia/Shanghai",
  "mappings": [],
  "mapping_name": "plant-a-deidentified-v1"
}
```

实际 `mappings` 应先使用 `/detect` 返回值，再逐列确认，不要提交空数组。

## 回放

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/replay/sessions` | `import_id` 与可选 `start`/`end` |
| GET | `/replay/session` | 当前会话元数据 |
| GET | `/replay/state` | 当前统一状态 |
| POST | `/replay/play`、`/replay/pause`、`/replay/step`、`/replay/reset` | 播放控制 |
| POST | `/replay/seek` | `{ "index": 6 }` 或 `{ "timestamp": "2025-01-01T00:06:00Z" }` |
| POST | `/replay/speed` | `{ "speed": 5 }` |
| POST | `/replay/close` | 关闭 UPLOADED 并切回 DEMO |

原有 `/api/virtual-plant/start|pause|step|reset|speed` 也通过统一服务控制当前引擎。UPLOADED 的场景、设备和 DEMO 快照写入返回 422。

## 错误约定

- 404：导入、Sheet、工艺单元、设备或快照不存在。
- 422：文件、映射、时间、单位、范围或模式限制不满足。
- 上传大小、扩展名、宏部件和空文件也在 422 范围。

API 当前没有认证层，不应直接暴露到不受信任网络。
