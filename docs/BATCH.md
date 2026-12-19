# 排口核算与预测验证

在数据接入导入 data/demo/deidentified_outlet_series.csv，打开归档中的排口分析，选择 300 秒和干气、绝压确认。仅对合成示例可直接使用这些条件。现场须核对仪器、温压基准、干湿基、时间同步及测点对应关系。

GET archive/{import_id}/gas-outlets 按版本列出候选排口，POST archive/gas-report 从同一归档版本、单元、位置取同一时刻四个 GOOD 读数，复用 [瞬时公式](GAS_RATE.md)。相邻两端都合格且间隔不超上限才用梯形法累计。覆盖率按有效时长除以分析跨度计算。没有有效区间时质量为空。导出 JSON 可复核逐时判断。不能外推缺口、替代全厂盘查或用作设备指令。

示例 188 个时点中 186 个合格，955 分钟中纳入 905 分钟，两端异常影响 20 分钟，超长间隔 30 分钟。部分累计 7.53405 kg CH₄。测试时同时核查空值与真零、版本冲突和跨缺口窗口。

## 如何读预测结果

基准指简单可复现的比较方法，如沿用上一值。用连续四步预测下一步，至少 60 个窗口，按时间先后分 70% 训练和 30% 测试。每次可用此前真实观测，无多步外推。残差森林学习相对上一值的变化，相对尺度森林尝试消除站点量级差异。MAE 是平均绝对误差，RMSE 更强调大误差，偏差保留方向。阈值为研发选择。合成样本 116/50 窗口的残差森林 MAE 约 0.01539，沿用上一值 0.01662 kg CH₄/h。不能据此宣称现场精度。

## 外部验证

[Knappe 等公开数据 v1](https://data.mendeley.com/datasets/s6jmnhmyzf/1) 的爱尔兰分散式系统，取连续甲烷中 ST Chamber 2 的 500 条观测。单位是 µmol/(m²·s) 表面通量，和排口质量流率不可混用。下载 flux_data.csv 后执行 python -m backend.research.flux_benchmark work/s6jmnhmyzf/flux_data.csv。只比较五分钟历史滞后特征，不引入排口温压等变量。[哈希、时间范围和完整指标](research/flux_benchmark.json)。

|测试 MAE|沿用上一值|四步均值|残差森林|相对尺度森林|
|---|---:|---:|---:|---:|
|A 时间留出 73 个|0.57986|0.59046|0.96904|0.67486|
|B 时间留出 47 个|0.07259|0.06506|0.07023|0.07041|
|B 训练 A 测试|0.65407|0.57957|0.62799|0.56040|
|A 训练 B 测试|0.03110|0.03069|0.45464|0.04544|

两个时间留出均有简单基准胜出。相对尺度方案是观察初次结果后提出的探索，需要独立复验。跨站还混有年份差异，A 训练 B 测试使用较晚年份训练，只能研究迁移。下阶段需多季节、多厂盲测，比较高峰漏报和误差区间。参考 [UNEP-DHI 指南](https://unepdhi.org/wp-content/uploads/sites/2/2025/12/Wastewater-Treatment-Solutions-for-Climate-Mitigation-A-Practical-Guide-final.pdf#page=47) 和 [时序验证示例](https://scikit-learn.org/stable/auto_examples/applications/plot_time_series_lagged_features.html)。
