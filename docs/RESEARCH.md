# 研究与设计记录

## 数据检查

[五城实测验证与复现方法](research/plant_ef.md) · [详细结果](research/plant_ef_benchmark.json)。已按合并范围恢复 36 个站点格，核实 COD 去除口径、论文和数据许可。105 厂跨城市验证未见仅凭工艺使用随机森林的稳定优势。

## 借鉴与验证假设

- [Xylem Vue 德国 Cuxhaven 案例](https://www.xylem.com/siteassets/support/case-studies/case-studies-pdf/ewesasser-case-study-en.pdf) 将曝气、药耗和出水要求一起考虑。拟在方案比较时同时展示约束余量、能耗及排放。厂商结果不可直接外推。
- [Autodesk InfoWorks ICM](https://www.autodesk.com/products/infoworks-icm/overview) 的场景管理用于排水系统。拟借鉴其场景组织方式，为每次推演绑定输入快照、参数差异与结果，保持回放原始数据不变。
- [全尺度污水厂混合建模研究](https://www.sciencedirect.com/science/article/pii/S0301479724014889) 涉及 N₂O、CO₂ 和水质。拟研究机理估算加机器学习残差校正。迁移到甲烷尚待验证。
- 试验设计：将水中浓度、气相浓度、质量速率作为不同目标。按时间滚动验证，按季节和厂站分组。比较持平、季节基线、树模型和序列模型，用 MAE、峰值漏报率和区间覆盖率评估。屏蔽未来信息和沿用读数形成的伪标签。缺乏质量速率标签时只评估有实测标签的目标。

## 七天合成数据的高值复核

使用 backend/tests/shadow_week.py，168 个每小时目标中有 149 期已发且核算有效，15 期未发但有有效核算，4 期未知。对预先设定的演示线 1.2 kg CH₄/h，最低提前量 0 秒，53 个高值期含 1 期未发。四法共同核对 119 期，其中 36 期为高值，残差森林命中 35 期。扩大到已知高值时，16 期没有森林输出，不能把共同样本上的命中率当成全过程命中率。

在看到七天数据后增加探索性对照。python backend/tests/fallback_week.py 逐期读取已保存的预测，森林没有给出估计时才使用同次持平估计，不补发。见 [六组参数结果](research/fallback_week.json)。1.2 线下持平命中 46 期、误报 6 期，森林命中 35 期、误报 2 期，组合命中 49 期、误报 3 期。若最低提前量提高到 3595 秒，则三者分别命中 19、14、20 期。误报仅统计及时输出，有效预测机会不同。1.3 线仅有 3 个高值期。全部为合成流程测试，阈值不适用于生产，未将组合规则发布为预警。下一步用独立数据冻结口径后评估，区分连续多期与独立事件。

## 2026-12-25 · 甲烷模型调研与实测对照

见 [模型调研与实测对照](research/model_selection.md) 和 [逐折结果](research/flux_candidates.json)。
