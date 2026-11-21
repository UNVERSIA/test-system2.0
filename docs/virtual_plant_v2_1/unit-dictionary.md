# 单位字典与转换边界

唯一转换实现：`backend/app/data_ingestion/units.py`。页面和路由不散落换算公式。未提供原单位时，只有在用户确认映射后才按该指标标准单位处理；不兼容单位、非有限数、非数值会隔离并说明原因。

| 指标 | 标准单位 | 已登记输入与关系 |
|---|---|---|
| `flow`、`reflux_flow`、`pump_flow` | m³/d | m³/d、m3/d ×1；m³/h、m3/h ×24；L/s ×86.4 |
| `level` | % | %、percent ×1 |
| `DO`、COD、NH3N、TN、TP、SS、`methane` | mg/L | mg/L ×1；g/L ×1000；µg/L、ug/L ×0.001 |
| `ch4_concentration` | %vol | %vol、% ×1；ppm ×0.0001 |
| `pH` | pH | pH、-、空 ×1 |
| `ORP` | mV | mV ×1；V ×1000 |
| `temperature`、`gas_temperature` | °C | °C、C、℃ 原值；K −273.15；°F 按 `(F−32)×5/9` |
| `gas_flow`、`ventilation_flow`、`blower_airflow` | m³/h | m³/h、m3/h、Nm³/h ×1；m³/d、m3/d ÷24；L/s ×3.6 |
| `gas_pressure` | kPa | kPa ×1；Pa ×0.001；MPa ×1000；bar ×100 |
| `blower_frequency`、`pump_frequency` | Hz | Hz ×1 |
| `blower_power`、`pump_power` | kW | kW ×1；W ×0.001；MW ×1000 |
| `dosing` | kg/d | kg/d ×1；kg/h ×24；g/h ×0.024 |
| `sludge_wasting` | m³/d | m³/d、m3/d ×1；m³/h、m3/h ×24 |

## 明确禁止的猜测

- L/h 不转换为 kg/d：缺少密度和配方依据，直接拒绝。
- mg/L 不转换为 m³/d：浓度与流量量纲不兼容。
- 不用空白、NaN、Inf 生成 0。
- 不因单位缺失而跨量纲推断。

`Nm³/h` 当前按登记的 m³/h 数值保留，不执行标态／实际态换算；如业务需要二者互算，必须另行提供温压基准、气体条件和已核验公式，不能把本项视为已完成标态校正。
