# 只读网关接入与变化复核

## 建议交接演示

1. 在 G 盘仓库根执行 `python backend/research/demo_gateway.py`。它创建独立的 work/gateway-demo-* 目录，每六秒生成一份合成快照，共 120 份。只写新建演示目录。终端将打印一条设置环境变量的命令。
2. 在第二个 PowerShell 窗口进入仓库，执行上一步打印的命令，再进入 frontend 执行 `npm.cmd run dev -- --host 127.0.0.1`。独立启动后端时应在启动后端的终端设置变量。服务启动时读取配置，默认关闭。
3. 打开「数据接入 → 只读网关监测」，选择 GAS-01。等待至少六次连续采样，合成流每十二次产生一次明显变化。液位有意设成过期，溶解氧间歇标为 BAD。关掉生成器，超过台账允许时长后读数变空。停止服务并清除当前终端的 WATER_GATEWAY_DIR 后重启即可关闭。
4. 监测只读 GET /api/virtual-plant/monitor?tag=GAS-01。监测与 DEMO 和 UPLOADED 引擎相互独立。仿真页面数据模式不代表网关连接状态。

## 网关交付约定

应用读取本地目录中的 register.json 和 latest.csv。使用单后端进程。目录由部署人员通过 WATER_GATEWAY_DIR 指定。厂内网关负责将已授权的位号数据导出到隔离区。分配应用账号只读权限，禁止应用连接控制设备。推荐导出端写同目录临时文件后原子替换快照，台账由授权人员单独维护。应用仅写项目 data/processed/gateway/monitor.sqlite3 缓存。演示与现场部署使用不同实例。

台账参考 [合成台账](../data/demo/gateway-register.json)。UTF-8，可带 BOM。必须明确 site、synthetic 和 1 至 256 个唯一位号。每点登记 tag、name、unit_id、metric、unit 和 max_age_s。单元来自当前仿真配置，现场需逐项校对。metric 和单位使用 backend/app/data_ingestion/units.py。单位必须与登记字符串一致。每个输入文件最多 1 MiB。

```csv
tag,timestamp,value,unit,quality
GAS-01,2026-01-01T08:00:00+08:00,1900,ppm,GOOD
```

时间须带时区，后端统一 UTC，界面按浏览器本地时间显示。表头及顺序固定。每个快照每个位号至多一行。服务每五秒轮询，页面每五秒刷新，采集心跳超过十五秒视为离线。快照可能漏掉两次轮询间的短时事件。该接口没有 OPC UA、PLC 写入或直接订阅能力。

- 未登记位号、重复位号、未来或无时区时间戳、同一位号时间回退和同时刻标准化结果冲突会拒绝整批。原子事务避免半批生效。文件失联、格式或缓存异常期间隐藏当前值。恢复后自动继续。
- 缺报、非 GOOD、空白、非有限数、单位错误和过期均不提供当前数值。水中甲烷和 DO 不接受负值，液位百分比和气相体积分数限制在 0 到 100。其他量程需现场核定。真实零保留。
- 位号是仪表的稳定标识。不同台账内容生成不同版本，版本内每个位号缓存最近 120 条不同时间戳的标准化记录，跨重启保留。旧版本尚无自动清理。缓存不保留所有原始行，不能承担合规存档，原始记录由网关独立留存。
- 仅甲烷测点可选填 change_limit，使用标准单位。水中为 mg/L，气相为 %vol 的百分点。当前数值减去前五次有效记录的中位数，绝对值达到设定值时提示复核。六条必须均有效，连续时间间隔不大于 max_age_s，当前读数必须新鲜。提示仅在所选测点详情中显示。样例 0.05 个百分点仅用于演示。规则没有推断泄漏、排放量或操作策略的能力。
- 部署前须核实系统时钟、位号、采样频率、单位、量程、质量码转换、复核规则、访问权限、备份和数据保存期。当前仅供可信单机验证，无多租户隔离或真实厂站验收。

## 测试

仓库根运行 `python -m pytest -q`。浏览器联调在独立测试环境执行，使用测试专用 work/gateway-e2e，不能指向现场目录。先关闭占用测试端口的同项目实例。

```powershell
$env:WATER_GATEWAY_DIR = Join-Path (Get-Location) 'work\gateway-e2e'
Set-Location frontend
npm.cmd run test:e2e -- gateway.spec.ts virtual-plant-v1 virtual-plant-v2-1 --trace off
```

未设置测试目录时网关联调用例自动跳过。调试入口为 monitor.py、main.py 的 lifespan 和 GatewayMonitor.vue。脚本通过临时 CSV 文件替换模拟网关更新，不使用模拟 HTTP 响应。
