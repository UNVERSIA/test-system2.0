# 字段字典

## 标准指标

| `standard_tag` | 含义 | 标准单位／类型 | UPLOADED 用途 |
|---|---|---|---|
| `flow` | 水流量 | m³/d | 单元出流；粗格栅同时作为总进水 |
| `level` | 液位 | % | 单元液位与 3D 水面 |
| `DO` | 溶解氧 | mg/L | 水质、测点、趋势 |
| `ORP` | 氧化还原电位 | mV | 水质、测点 |
| `pH` | 酸碱度 | pH | 水质、测点 |
| `temperature` | 水温／记录温度 | °C | 水质、测点；甲烷前置条件可作为温度记录 |
| `COD` | 化学需氧量 | mg/L | 水质、测点、历史 |
| `NH3N` | 氨氮 | mg/L | 水质、测点 |
| `TN` | 总氮 | mg/L | 水质、测点 |
| `TP` | 总磷 | mg/L | 水质、测点 |
| `SS` | 悬浮物 | mg/L | 水质、测点 |
| `methane` | 溶解甲烷／界面甲烷记录 | mg/L | 甲烷值、未核验风险分级、告警、趋势 |
| `ch4_concentration` | TDLAS 气相甲烷浓度 | %vol | 浓度记录与对齐，不直接等于质量排放 |
| `gas_flow` | 气体流量 | m³/h | 对齐与排放前置条件 |
| `ventilation_flow` | 通风流量 | m³/h | 对齐与排放前置条件 |
| `gas_temperature` | 气体温度 | °C | 对齐与排放前置条件 |
| `gas_pressure` | 气体压力 | kPa | 对齐与排放前置条件 |
| `blower_status` | 风机状态 | 状态文本 | 设备与单元状态 |
| `blower_frequency` | 风机频率 | Hz | 设备参数 |
| `blower_airflow` | 风机风量 | m³/h | 过程记录 |
| `blower_power` | 风机功率 | kW | 设备功率 |
| `pump_status` | 泵状态 | 状态文本 | 设备与单元状态 |
| `pump_frequency` | 泵频率 | Hz | 设备参数 |
| `pump_flow` | 泵流量 | m³/d | 过程记录 |
| `pump_power` | 泵功率 | kW | 设备功率 |
| `reflux_flow` | 回流量 | m³/d | 过程记录 |
| `dosing` | 加药质量流量 | kg/d | 过程记录；体积流量不自动换算 |
| `sludge_wasting` | 污泥排放量 | m³/d | 过程记录 |
| `equipment_status` | 通用设备状态 | 状态文本 | 需结合设备 ID／类型核查 |
| `quality_code` | 来源质量码 | 文本 | 审计与告警，不自动删值 |

## 结构与溯源字段

| 字段 | 说明 |
|---|---|
| `timestamp` | 标准记录中的 aware datetime；无时区原始时间按确认时区转 UTC |
| `unit_id` | 受控工艺单元 ID，不使用中文别名作为内部主键 |
| `source_tag` | 原始点位标识 |
| `value` | 转换后的有限数值；缺测为 `null` |
| `status_value` | 规范化小写状态文本；与数值互斥 |
| `unit` | 标准单位 |
| `quality_code` | 原始质量码；未提供时为 `UNKNOWN` |
| `source_row` | 源文件行号，便于回查 |
| `original_value` | 转换前的原始值 |
| `equipment_id` | 可选设备 ID |
| `sensor_location` | 可选测点位置 |
| `indoor_outdoor` | 可选室内／室外条件 |
| `ventilation_condition` | 可选罩体或通风条件 |

## 可用性显示

- `ok`：当前记录有值。
- `no_record`：该单元配置了此指标，但当前或历史记录为空，显示“无记录”。
- `no_sensor`：上传文件未提供该单元指标，显示“无测点”。

这些状态不互相替代，不用 0 代替空值。
