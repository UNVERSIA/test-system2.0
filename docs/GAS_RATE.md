# 单出口干气甲烷质量流率试算

## 如何复现

在数据接入页上传 data/demo/deidentified_gas_outlet_demo.csv（合成，不是实测），按默认识别完成审计、标准化、进入回放。在三维水厂选择除臭系统，暂停在首帧，核对出口 A 的源行和单位。样例设定为同一密闭出口同步干基测量、实际工况体积流量、绝对压力。勾选确认再试算，约为 0.71574 kg CH₄/h。切换出口 B 或前进一步，气量缺失应导致试算不可用。沿用值不得参与计算。

## 物理依据与范围

[美国 EPA 气体换算说明](https://www3.epa.gov/ceampubl/learn2model/part-two/onsite/doc/Indoor%20Air%20Unit%20Conversions.pdf) 给出理想气体状态关系。将单位时间体积流量乘以气相甲烷摩尔分数，按工况折算甲烷摩尔流率，再乘以摩尔质量。采用 [NIST 甲烷相对分子质量](https://webbook.nist.gov/cgi/cbook.cgi?Name=methane) 和 [CODATA 气体常数](https://physics.nist.gov/cgi-bin/cuu/Value?r=)。

dry-outlet-ideal-v1

    kg CH₄/h = (%vol / 100) × Q(m³/h) × P绝压(kPa) × 1000 × 0.0160425 / [8.314462618 × (气温°C + 273.15)]

工况指仪表实际温压，标况指预先约定的参考温压。Nm³/h 仅保留，参考条件未核实前不做等值换算。干基指去除水蒸气影响后的基准。表压相对当地大气压，绝压以真空为零点。需要由仪表资料及现场人员确认这些口径，不能凭单位推断。

仅支持同一回放、工艺单元、出口位置和时间戳，每项唯一、单位显式、质量码 GOOD、通过工程范围筛查的长表记录。旧版导入缺少溯源字段，需要重新导入。出口位置由数据提供方填写，未自动核实空间一致性。高压、非理想气体、湿气、逸散面源和风机风量不适用。未扣进气背景，未计收集率或销毁率。结果不进入排放账户，不用于合规、联锁或净减排声明。

## 接口

POST /api/virtual-plant/ingestion/replay/gas-rate，传 session_id、timestamp（带时区）、unit_id、location、confirmed_dry_absolute。默认仅检查，返回 issues、sources、inputs、formula、kg_ch4_h、scope。切换会话后旧请求被拒绝。勾选仅针对本次试算，不作为现场校验证书。

## 批次变化分解

[排口分析](BATCH.md)在纳入积分的相邻区间中选取绝对流率差最大的一对，返回 change。以起点为基准，按顺序将浓度、气量、绝压、气温换成终点读数，每次记录公式输出的增量。对全部 24 种顺序取平均，得到每项的带符号贡献，和等于终点减起点的流率差（浮点误差除外）。单位 kg CH₄/h。未确认或没有有效区间返回空值。该方法解释公式的输入变化，不能判断工艺因果或推导设备操作。
