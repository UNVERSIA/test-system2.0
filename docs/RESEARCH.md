# 研究与设计记录

## 数据检查

[五城实测验证与复现方法](research/plant_ef.md) · [详细结果](research/plant_ef_benchmark.json)。已按合并范围恢复 36 个站点格，核实 COD 去除口径、论文和数据许可。105 厂跨城市验证未见仅凭工艺使用随机森林的稳定优势。

## 借鉴与验证假设

- [Xylem Vue 德国 Cuxhaven 案例](https://www.xylem.com/siteassets/support/case-studies/case-studies-pdf/ewesasser-case-study-en.pdf) 将曝气、药耗和出水要求一起考虑。拟在方案比较时同时展示约束余量、能耗及排放。厂商结果不可直接外推。
- [Autodesk InfoWorks ICM](https://www.autodesk.com/products/infoworks-icm/overview) 的场景管理用于排水系统。拟借鉴其场景组织方式，为每次推演绑定输入快照、参数差异与结果，保持回放原始数据不变。
- [全尺度污水厂混合建模研究](https://www.sciencedirect.com/science/article/pii/S0301479724014889) 涉及 N₂O、CO₂ 和水质。拟研究机理估算加机器学习残差校正。迁移到甲烷尚待验证。
- 试验设计：将水中浓度、气相浓度、质量速率作为不同目标。按时间滚动验证，按季节和厂站分组。比较持平、季节基线、树模型和序列模型，用 MAE、峰值漏报率和区间覆盖率评估。屏蔽未来信息和沿用读数形成的伪标签。缺乏质量速率标签时只评估有实测标签的目标。
