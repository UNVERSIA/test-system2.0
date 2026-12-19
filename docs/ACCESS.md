# 单厂试点账号与事件处置

## 运行边界

每个厂站独立部署应用、数据目录、浏览器站点和账号文件。仿真引擎、归档、聊天记录、因子库仍由单实例共享。不能把多个厂的历史数据放入同一实例后仅靠厂站名隔离。监测台账 site 须与账号文件中的 site 完全一致。厂站名来自人工配置，需现场核对数据源。

试点推荐使用 app.station:app 同源入口，独立 API 使用 app.pilot:app。两种入口均必须在服务进程环境中配置 WATER_ACCESS_FILE 和 WATER_DATA_DIR。新部署先按 [恢复说明](RECOVERY.md) 初始化数据目录，旧版试点先备份再恢复到独立目录。未设置变量、账号文件损坏或不可读时停止启动。app.main:app 保留旧的本机开发方式，未设置变量时允许匿名访问既有工作台、归档和仿真接口，禁止人工签收，网关仅接受明确标注 synthetic=true 的台账。不能将此开发入口对外开放，也不要用未授权实例打开试点数据目录。

## 角色与处置

|身份|允许操作|
|---|---|
|观察员 viewer|查看本网关测点、事件、三维配置、导出所见事件依据|
|值班员 operator|观察员权限以及签收、办结|
|管理员 admin|值班权限、仿真、归档、因子、预测及既有管理接口|

账号由部署人员在本地维护，浏览器不提供账号管理。角色检查在后端执行。受保护服务只公开登录、是否启用登录的状态和预检请求。登录成功后浏览器进程内保存随机令牌，刷新需要重新登录。退出登录使服务器会话失效。会话在 30 分钟无请求或累计 8 小时后失效，自动轮询也会更新活动时间，离席必须主动退出。单进程每分钟累计失败 20 次后暂缓登录，最多 256 个会话。服务重启后会话清空。口令采用带随机盐的 scrypt 保存，N=32768、r=8、p=3。参考 [OWASP 口令存储](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)、[会话管理](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) 和 [授权](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)。

在网关监测的事件记录中选择异常，先签收再办结。每步需要 1 到 500 字的备注，记录服务器时间和登录账号。并发提交由 SQLite 事务及唯一约束处理。已办结只代表完成了人员交接或核查，仪表仍可能异常。恢复有效事件由采集器生成，不需签收。勾选仅未办结可浏览历史待办，每页 50 条。台账换版前先核对未办结项，旧版记录保留在原库中，界面只查询当前版本。采集失败期间不能提交处置记录。导出 JSON 含人员账号和备注，限授权内部保管。

## 安装与启动

1. 使用受访问控制的本地存储保管账号文件。账号文件不放仓库、网关目录、静态目录或前端环境变量内。G 盘用于开发，不作为已验收的生产数据盘。以下命令在独立试点副本的 backend 目录运行，先准备已有专用目录，将示例路径和站名改为部署值。

```powershell
$env:WATER_ACCESS_FILE = 'C:\StationPrivate\accounts.json'
$env:WATER_GATEWAY_DIR = 'C:\StationFeed'
$env:WATER_DATA_DIR = 'E:\StationData\North-01'
python -m app.access $env:WATER_ACCESS_FILE '示例厂' shift01 operator
python -m app.access $env:WATER_ACCESS_FILE '示例厂' audit01 viewer
python -m app.access $env:WATER_ACCESS_FILE '示例厂' manager01 admin
python -m app.release
python -m uvicorn app.station:app --host 127.0.0.1 --port 8000 --workers 1
```

2. 账号名限英文、数字、点、下划线和短横线。口令在交互终端输入两次，15 至 256 字符。重复指定同一账号会重设角色和口令。将角色写为 remove 删除指定账号。至少保留一个账号。变更后重启服务。
3. 先安装项目依赖，再按上方命令构建和启动，详见[单站发布](STATION.md)。如需分离部署，改用 app.pilot:app，前端执行 npm.cmd run build，通过同源 HTTPS 发布 frontend/dist，并把 /api 反代到本机后端。转发 Authorization，不记录口令和令牌。检查 VITE_API_BASE_URL 未指向其他服务。不要发布项目目录、数据库、配置文件或 Vite 开发服务器。未配置现场证书、反代、单点登录、多因素认证或外部审计，尚不能宣称生产验收。管理员启用助手等外部服务前应另行核对数据授权。

## 复验

在独立开发副本的根目录执行 python -m pytest -q 和 python backend/research/station_check.py。后者重新构建单站版，生成临时合成台账和随机测试账号，在 5174 端口启动浏览器用例，不复用已有服务。检查登录、签收、备注、办结、筛选、观察员只读与刷新。普通演示回归步骤见 GATEWAY.md。测试结果中的合成批次不代表现场数据。
