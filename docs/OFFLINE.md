# 寻清问碳单站离线版

目标为 Windows x64、CPython 3.10，含构建好的网页和本平台的依赖包（含可选 MQTT 接入所用的 Paho）。需预装带 venv、ensurepip 的 Python，不含 Python 本体、浏览器、账号、现场数据或 TensorFlow。离线试点不配置外部助手。网页无需 Node。以下命令在 PowerShell 中执行。只监听本机，远程访问需另行配置现场网络与 HTTPS。

## 安装

1. 先用 Get-FileHash -Algorithm SHA256 核对压缩包与另行取得的摘要。摘要用于检查文件一致性，不能证明来源。只使用可信交付件。
2. 解压到新建的短路径，例如 G:\W01。勿覆盖旧版本，安装后勿移动目录。进入解压目录执行以下命令。每一步只在上一步成功后继续。

~~~powershell
python -I -B station.py verify
python -I -B station.py install
~~~

安装仅从包内 wheel 创建独立 runtime，运行依赖检查。出现错误时不要启动，保留失败目录供核查，重新解压到另一个新目录。校验会检查原始交付文件，不覆盖解压后生成的 runtime、work 或厂站数据。不要在应用目录内增添配置文件或放置备份。

## 首次部署

先在应用目录之外准备受限目录 G:\StationPrivate 与 G:\StationData，以下站名和路径均为示例。账户命令交互输入口令。恢复旧站请跳过初始化及新建账号，按 RECOVERY.md 将备份恢复到新的空路径，关联对应账号。

~~~powershell
$env:WATER_ACCESS_FILE = 'G:\StationPrivate\accounts.json'
$env:WATER_DATA_DIR = 'G:\StationData\North-01'
Push-Location backend
..\runtime\Scripts\python.exe -B -m app.recovery init $env:WATER_DATA_DIR --site '示例厂'
..\runtime\Scripts\python.exe -B -m app.access $env:WATER_ACCESS_FILE '示例厂' manager01 admin
Pop-Location
python -I -B station.py serve
~~~

另见 ACCESS.md 的角色说明。维护命令从 backend 目录使用 ..\runtime\Scripts\python.exe -B 替代 python，避免产生多余的字节码。无需重新构建。每次新开终端须重新设置上述环境变量。按 GATEWAY.md 准备好授权的只读导出后才设置 WATER_GATEWAY_DIR。访问 http://127.0.0.1:8000/3d，核对页脚版本与 bundle.json 的 release 字段、管理员登录和相应角色权限。

## 升级与回退

停服后按 RECOVERY.md 留存旧版独立数据备份与校验摘要，另存对应账号与网关配置，保留原安装目录。新版本另装，用恢复出的新数据副本验证，切勿同时启动两版共用数据。验收失败时停新服务，切回原目录、原配置和原数据，重核版本及记录。若新版本已产生业务写入，先保留新库和差异记录，核对补录方案再恢复服务，禁止直接覆盖。安装成功不等同于现场验收。
