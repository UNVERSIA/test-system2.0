# 数据目录、模板与导入格式

## 目录约定

| 路径 | 用途 | Git 策略 |
|---|---|---|
| `data/incoming/<import_id>/` | 原始上传文件与清单 | 忽略 |
| `data/processed/<import_id>/` | 映射、标准化记录、审计报告 | 忽略 |
| `data/quarantine/<import_id>/` | 隔离行、原始内容和原因 | 忽略 |
| `data/mappings/runtime/` | 可复用运行时映射 | 忽略 |
| `data/mappings/default_aliases.json` | 脱敏默认别名 | 跟踪 |
| `data/templates/` | 空模板 | 跟踪 |
| `data/demo/` | 脱敏合成样例 | 跟踪 |

`import_id` 是服务端生成的不透明 ID，不使用用户文件名作为目录。原始与派生数据分离；日志默认忽略。

## 模板

- `plant_config_template.json`：水厂别名、单元、连接、设备、测点、来源和可信状态。当前页面仍使用脱敏示范拓扑；填写模板不会自动替换 3D 配置。
- `scada_tag_mapping_template.csv`：点位映射工作底稿，含采样间隔、值类型、合理范围、质量码和时区等字段。
- `runtime_timeseries_template.csv`：推荐长表字段。

## 可识别输入

- 扩展名：`.csv`、`.xlsx`；拒绝 XLSM、宏部件、可执行文件和无效 XLSX 容器。
- CSV 编码：UTF-8 BOM、UTF-8、GB18030、GBK。
- XLSX：多 Sheet，读取公式计算后的缓存值；单／双层表头。
- 双层表头以 `.` 连接，例如“好氧池”+“DO”→`好氧池.DO`。
- 展开后重名列会拒绝，避免静默覆盖。

## 宽表示例

```csv
时间戳,好氧池.DO(mg/L),厌氧池.甲烷(mg/L),质量码
2025-01-01 08:00:00,2.10,1.10,GOOD
2025-01-01 08:01:00,,1.35,BAD
```

## 长表示例

```csv
时间戳,工艺单元,标准点位,数值,原单位,质量码
2025-01-01 08:00:00,好氧池,DO,0.0021,g/L,GOOD
2025-01-01 08:01:00,好氧池,DO,,g/L,BAD
```

长表还支持 `source_tag`、`equipment_id`、`sensor_location`、`indoor_outdoor`、`ventilation_condition`。长表中的单元和指标必须能映射到受控字典，否则隔离。

## 映射与删除

自动映射只是建议，必须人工确认。`__ignore__` 不进入标准化；`__timestamp__`、`__unit__`、`__metric__`、`__value__`、`__quality__` 等是结构字段。

删除导入会删除原始文件、标准化结果、隔离数据和审计文件；若该导入正在回放，会先关闭回放。独立保存的可复用映射属于配置资产，不随该导入自动删除。
