# MQTT 单主题只读接入

仅接收经授权的厂站快照。使用 [Eclipse Paho Python](https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html) 2.1.0，MQTT 3.1.1，清洁会话，订阅请求 QoS 1。独立进程默认不开启。仅发送协议连接、订阅、保活和确认等报文，没有业务发布及设备写入功能。厂方须配置仅允许读取指定主题的账号并核对实际授权。示范服务 Demo.cmd 不接入外部消息。

## 输入约定

每条消息为 UTF-8 CSV，包含表头，整个载荷最多 1 MiB。台账 register.json 见 GATEWAY.md，位号不得重复。使用独立厂站主题，禁止通配符。主题与台账由部署方绑定，消息本身不携带厂站身份证明。示例时间须替换为实际带时区的同一采样时刻。

```csv
tag,timestamp,value,unit,quality
GAS-01,2026-12-01T10:00:00+08:00,2000,ppm,GOOD
QG-01,2026-12-01T10:00:00+08:00,1000,m3/h,GOOD
TG-01,2026-12-01T10:00:00+08:00,20,°C,GOOD
PG-01,2026-12-01T10:00:00+08:00,101325,Pa,GOOD
```

缺失位号按缺报处理，不沿用上一批。单位、质量、数值和各点时效沿用网关核查。上游需先聚合同步快照，不能分多次补发同一时刻的测点。只保留最新快照，采集器轮询间隔内的多批消息可能被覆盖。适合低频监视，无法保证完整历史、无丢帧或通知送达。历史记录另走批次导入。

## 安装版操作

在已安装的包根目录启动 PowerShell，替换示例主机、主题、台账及证书路径。目标快照目录必须尚不存在，父目录由部署方创建。保持快照目录与账号目录、安装目录和数据库目录分离。先使用接入预检核对台账及样例。

```powershell
$python = (Resolve-Path runtime/Scripts/python.exe).Path
$feed = 'G:\WaterSite\feed-v1'
Push-Location backend
& $python -B -m app.data_ingestion.mqtt_bridge $feed init G:\WaterSite\register.json broker.example.org station/one/snapshot --port 8883
& $python -B -m app.data_ingestion.mqtt_bridge $feed run --ca G:\WaterSite\ca.pem
Pop-Location
```

init 只执行一次，后续重启仅运行 run。正式启动强制 TLS 和主机名验证，默认使用系统信任链。按需提供 --cert 与 --key 指定客户端证书和私钥。账号密码由部署环境注入 WATER_MQTT_USER、WATER_MQTT_PASSWORD，禁止写入仓库。生产服务在独立进程按 START.md 配置 WATER_GATEWAY_DIR 指向同一 feed-v1。现场凭据和服务器尚未验证。

## 失败处理

- 同时只允许一个适配器持有该目录。切换台账须重新初始化新目录，旧版本记录先导出。
- 保留消息、重复消息、回退时刻不刷新有效期。同一时间不同字节视为冲突，混合时间、未来时间、未知位号及结构错误撤下 latest.csv。全批超过台账最大有效期也撤下。下一份更晚且合格的快照可恢复。
- 检测到断线或正常退出时把当前快照移至 last.csv，供重启防回退使用。两份文件均含厂内数据，应限制读取。网络故障检测有延迟，进程被强制终止时仍依赖网关时效判断。无消息时可能显示过期，不能单凭连接状态判断数据有效。
- 在经授权的测试环境核对订阅权限、拒绝发布、设备时钟、断连重订阅、重复消息、快照频率与平台实际采样覆盖率。未做生产消息服务器兼容、双向证书或高负载验收。
