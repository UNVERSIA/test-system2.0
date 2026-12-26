# 开发交接

项目 G:\Projects\test-system2.0，分支 feature/light-transparent-theme。先看 README.md 和 PROGRESS.md。旧版边界见 virtual_plant_v2_1/known-limitations.md。

项目根运行 python -m pytest -q。在 frontend 运行 npm.cmd run dev 可启动本地前后端，访问 /3d，在图层与动画中切换。验证命令 npm.cmd test、npm.cmd run build、npm.cmd run test:e2e -- virtual-plant-v2-1。V2.1 测试截图改至 frontend/test-results/virtual-plant。

接口改动：SensorState.sampled_at 表示最后一次采样时间，空值表示没有已知时间。上传记录从 backend/app/simulation/replay.py 进入 virtualPlant.ts 和 VirtualPlantScene.vue。沿用值不能当成新观测建模。回放保留各独立测点的最后观测。

backend/app/forecast.py 通过子进程调用旧模型。仅在独立验证 TensorFlow 环境后设置 WATER_LSTM_ENABLED=1 重启。旧模型工作目录为仓库根，未验证真实训练、模型权重加载或精度，尚无多厂隔离。默认使用持平基线。不得将结果用于自动控制。当前只用于本地开发。

## 数据接入与核算

按工艺单元、指标、设备、位置、原始点位分开。长表请提供测点和测点位置，宽表默认采用列名。多测点无默认代表值，单元层显示测点计数，在采样记录中查看明细。旧记录不能反推缺失的源单位与标识。单出口接口见 [试算说明](GAS_RATE.md)。

后续开发使用 G 盘，origin 指向 https://github.com/UNVERSIA/test-system2.0.git 。迁移前副本不再同步。G 盘卷有修复警告，运行数据与私有配置必须另有可靠备份。

## 历史回放交接

[归档操作和接口](ARCHIVE.md)。后端入口 backend/app/data_ingestion/archive.py，状态与增量回放在 backend/app/simulation/replay.py。前端为 ReplayArchive.vue 和 VirtualPlantPage.vue。用临时目录的 test_archive_restart_range_integrity_and_revision 验证重建服务后的恢复和损坏处理。test_incremental_replay_history_limit_and_rewind 验证长序列。V2.1 浏览器测试包含按厂站及批次检索和断点续播。当前只支持可信单机，不要把厂站标签当作访问控制。

## 测点与视图

[档案使用、接口及显示范围](POINTS.md)。三维与二维使用相同的 Pinia 选中状态。PointBook.vue 提供查找、记录核对和定位，PointHistory.vue 读取独立测点真实采样时间，ProcessEditor.vue 展示只读回放属性，VirtualPlantScene.vue 按工艺单元布局模型和测点。原始记录索引位于 ReplayEngine，按点位取有序切片，回放范围变化会更换会话。正式仪表标定与资产登记仍需设计。

## 单排口归档分析与回测

见 [核算、测试样本和公开数据验证](BATCH.md)。后端 40 项通过。待做大文件分段返回和独立现场验证。

## 厂区巡检工作台

[操作与回归测试](STUDIO.md)。已合并重复状态栏，增加总览与逐站近景、液位约束气泡和水面材质。开发以 G 盘工作树为准。

## 只读网关交接

[协议与复现步骤](GATEWAY.md)。backend/app/main.py 的 lifespan 启停单机采集器，data_ingestion/monitor.py 读取台账和快照。默认禁用。前端入口为数据接入页的 GatewayMonitor.vue。数据与示范、回放隔离。新增 backend/research/demo_gateway.py，可独立生成合成流。下一步处理站点授权、旧版本保留期、跨页面定位和事件审计。

## 网关事件与工艺定位交接

单机 SQLite events 表由 monitor.record_transitions 在写入采样的同一事务内创建和更新。事件使用版本和位号隔离，状态去重跨进程重启有效。GatewayMonitor.vue 提供详情、历史 JSON、三维定位入口。VirtualPlantScene.vue 接收独立 gateway 参数，只复用几何和相机。网关视图不调用仿真选择和控制，不显示推测的液位、设备或管线动画。监测页关闭时卸载地图。下一步仍需用户身份、厂站授权、事件签收、记录留存策略、真实图纸和现场数据验证。

## 账号与人工处置交接

[账号和部署入口](ACCESS.md)。app/access.py 实现账号配置、内存会话与后端角色检查。app/pilot.py 强制服务传入策略路径。monitor.py 的 reviews 表按事件和动作约束唯一，签收与办结独立于传感器状态。前端 AccessGate.vue 和 api.ts 管理会话，GatewayMonitor.vue 展示待办与处置记录。Vite 优先解析 TypeScript 源文件，避开历史 api.js 产物。下一步补充跨版本待办查询、部署备份与恢复演练。

## 厂站存储与离线恢复

[操作步骤与演练](RECOVERY.md)。试点入口现在同时要求账号文件和独立厂站目录。旧版实例先停机迁移，勿直接替换正在使用的数据。storage.py 管理 WATER_DATA_DIR，recovery.py 提供 init、backup、verify、restore。backend/research/recovery_drill.py 使用独立临时目录验证恢复后的 API。现场另行保管账号文件、网关台账、服务配置、清单摘要和对应代码版本。待补现场容量测试和停机目标。

## 排口报告验收

按 [批次说明](BATCH.md) 从数据接入进入排口分析。对照 [变化分解](GAS_RATE.md) 检查贡献之和。运行 frontend 下的 npm.cmd run test:e2e -- virtual-plant-v2-1 -g 历史批次覆盖率，检查 test-results/virtual-plant/outlet-report 的 HTML、PDF、JSON。下次浏览器测试会清理该目录。测试使用合成数据及临时批次，重导后批次编号和生成时间会变化。现场上线前需另做跨季节回测，记录每段实际高值样本量、漏报与误报。

## 池区三维巡检

先看 [近景巡检](INSPECTION.md)。视觉验收需覆盖好氧池、膜池、网关与缺测回放，注意无液位时不可残留前一站倒影。管件属于静态示意，后续需用现场设备清册和图纸建立对应关系。

## 二维运行总览验收

见 [工艺运行总览](FLOW_MONITOR.md)。从三维的甲烷异常告警进入总览，检查厌氧池、膜池污泥回流、好氧池三维定位。用排口回放样例检查气相双测点与沿用标记。布局与图标是示意，真实厂区需按图纸校对管线。前端运行 npm.cmd run test:e2e -- virtual-plant-v1 virtual-plant-v2-1，截图在 test-results/virtual-plant 下的 flow 文件中。

Playwright 自启服务使用未配置 Coze 的测试环境。若本机 5173 已启用外部助手，旧版未配置提示用例会在健康检查处停止，避免向外部服务发送测试请求。隔离测试通过不表示外部服务可用。

## 烷仔复核交接

[入口和边界](WANZI_REVIEW.md)。在 frontend 运行 npm.cmd test 和 npm.cmd run build。浏览器用例覆盖 gateway.spec.ts、virtual-plant-v2-1、wanzi-floating-assistant 和 migration-parity，网关用例须指定仓库 work/gateway-e2e 合成目录。授权验证在根目录运行 python backend/research/station_check.py，截图已改到 work/station-results。新目录仅用于 Playwright 输出，下次测试会清理。外部 Coze 连接上次返回 402，未再次请求。

## 三轮滚动验证

见 [批次算法及公开复验](BATCH.md)。合成排口 166 个窗口的报告现为三页，第三页展示 75 个测试时刻、每轮误差和高值比较。JSON 中 evaluation.rolling.folds 包含切点、选择段误差、区间半宽、逐时预测和各轮高值阈值。对照公开数据时使用 python -m backend.research.flux_benchmark work/s6jmnhmyzf/flux_data.csv，脚本核对源文件摘要。公开文件未随代码提交。未连接告警硬件。

## 历史工况比较验收

见 [历史工况比较](PERIODS.md)。使用排口合成批次，改为 300 秒最大间隔，从首时刻开始比较两个一小时区间。甲烷量与各区间逐条积分交叉核对。运行 python -m pytest backend/tests/test_periods.py -q，前端运行 npm.cmd run test:e2e -- virtual-plant-v2-1 migration-parity。检查材料不足、超限、零可行、基准缺项及重载错出口。真实试点仍须核验出水、水量、成本及电耗台账，当前仅甲烷量自动来自归档。

单站联调改用 [同源发布](STATION.md)。API 独立方案仍可用。站点适配前先核对旧启动目录产生的因子库和站点库，禁止默认合并。

甲烷公式和因子须可回查权威原文、表号、版本、单位、边界。参见 [核验台账](METHANE.md)。本轮全国标准信息公共服务平台项目 20230984-T-467 显示正在批准。交接时复查状态，不引用草案当正式依据。旧 COD 结果仅限演示，旧模拟数据需重新生成，不能与改动后序列拼接训练。预测和仿真参数仍待现场校准。

年度法 v2 支持直接录入 S 或依据 IPCC 表 6.6a 从原污泥干质量换算。核对台账是否记录消化前干基，混线需先分开。同一负荷不能在两种输入路径重复扣减。见 [核验台账](METHANE.md)。

三维示范首页改为全屏总览。需要完整面板时选择专业工作台，或直接使用 /3d?view=studio。回放和流程定位仍保留原工作台。仅为本地联调，下一步仍需核实实厂数据、因子和部署边界。

[运行台账](PERIODS.md) 已可随归档持久保存。交接需保留完整批次与台账，比较 JSON 不能独立恢复源记录。先用核算验证厂和 period_ledger.csv 复现，再核实厂站和计量边界。新增台账操作会保存原文，随批次一起删除。旧手填流程仍保留。

[多步预测](BATCH.md) 逐提前量独立筛选，导出 JSON 的 outlook 可审计每轮截止时间和末段预测。公开通量复算无稳定森林优势；现场应先固定评价方案并保持后续样本独立，核实高值漏报和时间覆盖。示例只有归档试预测，不用于控制。原有三页打印说明以新版有条件追加第 4 页为准。

## 事件复核交接

前后端同版更新。打开历史批次并勾选比较 AI，展开逐次复核。核对 JSON 中 final.events 下 eligible 等于所选方法 early、late、already_high、missed 之和。缺测前后分开检查，报告仅印摘要。试点需另留连续未参与开发的现场时段，记录实际到数和提示送达时间、仪表维护及人工复核结果。无已验证提前能力，保持只读。

## 分类森林实验交接

后端 risk.py 和前端 RiskReview.vue 同版部署。历史批次展开高值概率实验，核对各提前量曲线、断档、实际高点、末段 JSON。仅在应用内显示交互图，离线报告仍保持原四页。请同时检查误触发次数和误报点数。下一轮先验证现场同步外生变量的覆盖、到达时间与工艺时滞，使用新的时间段验证，禁止依据当前末段调参后继续称其为独立检验。

## 本机工作区和临时文件

在项目根目录使用 python project.py check 检查项目、数据、Python 与 Node 临时目录、npm 与 pip 缓存所在卷。python project.py dev 启动开发服务。unit、backend、browser、build、station-check 分别运行前端单测、后端测试、浏览器测试、构建和单站联调。临时文件落在项目 work 下，已被 Git 忽略。开发入口需要已安装依赖，使用本机 Node 24 验证。frontend 内直接运行 npm 脚本也会加载 project-env.mjs，frontend/.npmrc 将 npm 缓存放在项目卷。

只影响当前命令及其子进程。直接运行独立 Python、全局 npm 或其他应用仍可使用系统临时路径。显式指定的 WATER_DATA_DIR 优先，启动器不擅自迁移生产站点。运行中的机器应保留足够系统盘空间。交付物和临时文件不要放入对外提供下载的前端静态目录。

## 网关时效升级

升级前停服务并备份。新版本首次成功读入快照时按需增加 readings.first_seen。不可把旧版进程直接连回已升级的库。对照网关和采集机时钟，确认一条读数多次轮询后首次读取不变，旧数据不回填。按 [网关说明](GATEWAY.md) 导出时效记录，接下来需要现场采样计划、采集端导出时间、推理完成与操作员收件时间，方能验证端到端提前量。

## 四表联调

部署前按 GATEWAY.md 校验台账，不要把示例出口的确认字段直接用于现场。使用 gateway.spec.ts 的同出口用例复查缺压、补报、换算、导出、再次缺压和位号切换。接入试点需用独立仪表和实际校准记录核查气量口径、压力基准及采样时钟。当前只计算单出口瞬时估算，未写入控制设备或自动累计厂级排放。

## 网关批次交接

同版升级前后端。按 GATEWAY.md 配置出口，在只读监测展开四表同步，使用管理员或隔离合成环境执行归档。浏览器调用 POST /api/virtual-plant/monitor/archive，仅向本站写入批次。测试覆盖 156 个时刻、重启、归档后多步回测和坏质量端点排除。上线前确认真实导出周期、原始文件保管、旧版本与重复批次占用。下阶段用归档首读时间检查预测输入可用性。

## 到数延迟复核交接

新建网关归档后勾选比较 AI，进入预测复核，展开「扣除采集延迟后还剩多久？」。核对 JSON 的 outlook.protocol、各轮 train_ready、test_ready、final.timing 及逐点 remaining_s。打印页列出各提前量及时数及过时数。旧批次不回填时间。合成测试 seed_gateway_batch.py 仅供 gateway.spec.ts 在专用网关目录调用。试点还需记录真实推理结束和通知到达时刻。

按 PILOT_PLAN.md 核对首站资料。只读试预测默认关闭，按 GATEWAY.md 设置周期。检查后台不依赖界面、重启不重复、目标缺报不补零和模型共同核对样本量。按期发出统计见下文，通知耗时尚未核实。

## 2026-12-20 · 桌面网页与手机巡检

交付预览使用完整视口截图。work/home-night.png 与 home-phone.png 来自 /3d 示例，web-desktop.png 与 web-phone.png 来自专用合成网关。复测 1440×900 和 390×844，点好氧池进入近景再返回，网关切换列表与详情。待真机核验地址栏伸缩、横屏、长列表和低性能设备。

## 2026-12-20 · 主鼓风机剖视

BlowerCutaway.vue 按需加载，blowerModel.ts 负责几何、拾取、旋转和释放。对话框开启时暂停背景厂区绘制，后台仿真继续。只读网关和回放不启用。联调前需核实机型、铭牌、实际供气分支和设备位号。未经确认不得将示范图用于现场操作。

## 2026-12-20 · 试预测覆盖率

复测 backend/tests/test_shadow.py 和 gateway.spec.ts 的只读试预测。网关台账周期需与厂方逐秒对齐，导出核对首个目标、最后成功轮询、累计应发、未发与计划外次数。启动前缺口和实际通知到达仍需现场记录。详见 GATEWAY.md。

## 2026-12-20 · 离线安装与恢复

安装手册见 OFFLINE.md。Windows x64 CPython 3.10 构建机先按 STATION.md 构建厂站版，然后在根目录运行以下命令。构建器只接受已纳入 Git 的运行源码，取锁文件中指定摘要对应的 wheel。顶层依赖见 backend/station-requirements.txt，实际打包使用含间接依赖的完整锁。生成 ZIP 存在 work 下，每次交付单独留存摘要，不能仅靠网页版本号识别离线依赖变化。请勿提交离线包、运行环境或现场配置。

~~~powershell
python -m pip download --only-binary=:all: --require-hashes -r backend/station-win310.lock -d work/station-wheels
python backend/research/station_package.py
~~~

将 ZIP 解压至新目录，完成 install 后，在开发仓库运行 python backend/research/station_check.py --installed work/W01（按实际替换目录）。需要本地 8000 端口空闲，使用临时合成数据。检查登录、签收办结、页面和关卡，停服后使用安装版 Python 备份并恢复，比较操作记录。发布校验现覆盖 backend/app 下 Python、demo_plant.json、七个 GitHub 运行模块和网页，旧 Streamlit 界面不打包。现场验收须另做目标机冷启动、HTTPS、完整升级回退和数据迁移。

## 2026-12-20 · 首站数据预检

管理员进入数据接入 → 接入预检。后端 POST /api/virtual-plant/monitor/preflight?register_bytes=N，原始台账字节接原始 CSV 字节，各不超过 1 MiB。schema 为 gateway-readiness-v1。两份文件在内存处理，接口不修改采集状态。命令行见 GATEWAY.md。报告里的问题数包括整批、测点和出口，不能直接当作异常测点数。合成验收检查 400 条格式问题叠加 1 条出口阻断，明细最多 300 条。

## 2026-12-20 · 交付优先级

交付基准 ab1450c2f5a0。优先处理会影响安装、授权接入、数值正确性、归档恢复和试点验收的问题。新界面和模型研究排在其后。安装后先用 Demo.cmd 走演示，正式站点按 START.md 单独部署。演示端口 8018，正式本机端口 8000，禁止共用数据。开发机可用 work/W03/runtime/Scripts/python.exe -I -B backend/research/check_demo.py work/W03 验证合成服务，随后用 python backend/research/station_check.py --installed work/W03 复核角色和恢复。

backend/tests/shadow_week.py 用模拟时间按小时逐点生成七天合成记录，实际调用四种预测方法，写入 work/shadow-week.json。网关浏览器测试中一项回放该文件，另一项实时读写专用合成网关，校验按期发出、提前量和导出。不要把合成误差用于描述厂站能力。

## 五城验证与首站招募

目前无合作厂及现场数据。先用 [首访单](PILOT.md) 找到真实需求和复核负责人。研究脚本及数据版本见 [五城实验](research/plant_ef.md)，不可将其预测值接入正式报表。

## 2026-12-20 · 班次交接与压缩演练

离线版 62ecc4158d7d。操作见 START.md，访谈见 PILOT.md。演练和普通演示都用 8018，二选一。演练为独立进程，模拟维护使用 MAINTENANCE 质量码，不能自动判定现场故障原因。

GET /api/virtual-plant/monitor/shift 参数为当前台账 revision、带时区的 start、可选 end，返回 shift-v1。必须是已登录的本站用户。观察员可导出，与事件记录的读取范围一致。界面使用北京时间，接口返回 UTC。按检查时间计算左闭右开区间，最长 24 小时。快照包含本班新增、班前未办结、本班办结和此前已经办结但末次状态仍是该事件的异常，忽略结束时刻及之后的处置。未见恢复按测点去重，未办结按事件计数。未见恢复表示最后观测状态异常，采集空档期间真实情况未知。输出超过 5000 条时明确拒绝，不提供截断的交接单。

当前功能可导出记录，不能证明接班人已阅读。真实试点需核对各班次授权、备注保留期限、停采区间和签收责任。修改台账会切换版本，切换前先导出原版本交接单。严禁把无事件等同于无故障。

验证命令（仓库根目录，W05 是本次独立安装路径）：

```powershell
python -m pytest backend/tests/test_monitor.py backend/tests/test_access.py backend/tests/test_gateway_outlet.py -q
python backend/research/station_check.py --installed work/W05
work/W05/runtime/Scripts/python.exe -I -B backend/research/check_demo.py work/W05 --drill
```

## 2026-12-20 · 未发预测时段复核

工作目录 G:/Projects/test-system2.0，分支 feature/light-transparent-theme。恢复时先看 GATEWAY.md 末尾。下一步将未发观测和已发核对分开呈现，事先确定研究阈值和提前量，区分模型判断偏低、未发、迟发及无有效观测，核查历史覆盖和表增长后再构建、验收新包。尚无合作厂或现场数据。复测命令 python -m pytest backend/tests/test_shadow_period.py backend/tests/test_shadow.py backend/tests/test_gateway_outlet.py -q。

## 2026-12-25 · 恢复开发与高值复核

G 盘分支 feature/light-transparent-theme 的站点版 35c7e095fed3 含 87182e6 的未发期留存。接口字段见 GATEWAY.md，管理员入口见 START.md。高值线为手动研究参数，未保存为厂站报警设置。离线实验见 RESEARCH.md。复测运行 python -m pytest backend/tests/test_shadow_period.py backend/tests/test_shadow.py -q，另在专用合成网关目录执行 gateway.spec.ts 的一周合成与只读试预测两项测试。后续先补连续事件起点和通知延时，再评估回退策略。无现场验证，历史记录可能不全，shadow_unissued 仍需评估容量与保留期。

## 2026-12-25 · 甲烷模型调研与实测对照

见 research/model_selection.md。下一步将指数平滑接入独立旁路，保留现有四法比较的分母，防止新模型缺席改变历史结果。离线研究未打入 35c7e095fed3。

## 2026-12-26 · 趋势与巡检

工作目录 G:/Projects/test-system2.0。技术选型见 TWIN_ROUTE.md。W08 压缩包校验通过，复用 W06 相同锁文件和依赖包的运行环境测试演示服务，未做 W08 新装。趋势对照见 GATEWAY.md，不回填历史。后续优先处理连续高值事件、设备定位和只读采集。

## 2026-12-26 · 首次升高复核

rises 字段口径见 GATEWAY.md。W09 压缩包校验通过，复用 W06 同版本依赖测试演示服务，未重新安装。下一步将起点判别与误报成本联合评估，并继续只读数据源和三维定位。未采集通知送达或实际操作时间。

## 2026-12-26 · MQTT 接入

独立订阅器见 MQTT.md。开发环境安装 paho-mqtt==2.1.0，运行 python -m pytest backend/tests/test_mqtt_bridge.py -q，另用 python backend/research/check_mqtt.py work/W10 对已安装客户端做本机 TLS 测试，须有 OpenSSL。此版定位为低频最新快照，轮询间可能丢帧。未验证厂站 ACL、双向认证、生产流量或 OPC UA。接下来优先验证连续采样覆盖率和断流期间的追溯。

## MQTT 连续采样与断流补读

替代上一条的最新快照模式，升级与容量见 MQTT.md。mqtt_log.py 负责顺序缓存，monitor.py 在监测库持久化读取位置，shadow.py 在后续仍有积压时延后缺测判定。复测 test_mqtt_bridge.py、test_monitor.py、test_gateway_outlet.py、test_shadow.py、test_shadow_period.py。下一步用授权测试代理核对消息频率、连续覆盖与实际断流损失，无现场验证前不得宣称无损。

站点版 c3c79dea32f1 已在 work/W11 全新安装。新增跨页预测复测，目标样本在第二页且首次读取晚于有效期时记为无效，不能算命中或直接判缺失。相关测试共 62 项通过。check_mqtt.py 两次本机 TLS 连接、station_check.py 三角色网页操作、含坏值与缺报的预检报告比对（6 项问题）和离线恢复通过。包 SHA-256 为 7d6c25595166c2b8a553e413235657e5a2b8837383656580735fa152254c1792。

## 三维异常巡检与事件对照

操作见 GATEWAY.md，按台账顺序遍历待核查位号，事件时间仅精确匹配。测点绑定到工艺单元，尚无实测坐标。按 GATEWAY.md 设置 WATER_GATEWAY_DIR，用开发模式执行 gateway.spec.ts，勿将新建空目录设为正式 WATER_DATA_DIR。复测 390 像素模拟宽度和桌面端，仍需真机与授权台账验证。

## 自适应趋势与首次升高对照

自适应趋势和同一时刻对照口径见 GATEWAY.md。shadow.py 写入 slope，rise.py 只读已保存预测，ShadowPeriod.vue 展示同一时刻对照。使用 backend/tests/shadow_week.py 和 gateway.spec.ts 的一周合成用例复现。下一步需以独立时段评估断流后的冷启动，不可按现有七天结果调参后再以同一周宣称提升。无现场验证。

## 冷启动复验与预测覆盖

见 GATEWAY.md、research/model_selection.md 及 research/flux_restart.json。shadow.window_status 与试预测入口共用四期规则。rise.py 统计查询内部恢复段，不能推定通信故障。执行 test_restart.py 和 gateway.spec.ts 的一周合成用例复核。公开表面通量仅供探索，下一步需要独立排口验证，数据缺席期间继续提升三维现场巡检。

## 集气设备三维巡检

操作与边界见 TWIN_ROUTE.md。gasSkid.ts 为示范几何，VirtualPlantScene.vue 处理镜头，首页第 16 站与网关三维定位复用。检查 virtual-plant-v1.spec.ts 除臭系统巡检、gateway.spec.ts 网关持续读取、station_check.py --installed work/W16。下一步核查其他单元显示指标与实际介质的对应，测点须按台账绑定。

## 三维巡检的介质与时间核对

见 TWIN_ROUTE.md。更换 demo_plant.json 时无水相入口的 initial_methane_mg_l 填 null。检查 replay.py、UnitTrendChart.vue 和 VirtualPlantPage.vue。回归顺序为高值水样、仅气样、质量异常水样、合格零值。确认沿用不重报，待核有原值，零值可见。下一步核查其他指标的历史补值及跨仪表时间对齐，现场仍缺台账和独立实测序列。

## 错时采样回归

见 TWIN_ROUTE.md。先看 test_asynchronous_history_keeps_raw_quality_without_forward_fill，再看 virtual-plant-v2-1.spec.ts 的 08:04 BAD 帧和 08:05 断线后首点。ReplayEngine._record_history 保留质量码，_current_flow 读取当前帧，单元快照仍可沿用。回放前端检查 sampleNote、UnitTrendChart 与 VirtualPlantScene。下一步核查设备状态沿用期间事件列表是否重复累加，以及整批停采期间的连线策略。

## 设备事件与动画

ReplayEngine._equipment_changes 按整帧归并，_open_equipment 以单元和设备编号保存未解除异常。倒退重放必须清空并从所选窗口起点重建。状态时间见 EquipmentState.status_sampled_at。详见 TWIN_ROUTE.md。检查 test_equipment_episodes_survive_held_frames_conflicts_and_rewind 和 virtual-plant-v2-1.spec.ts 设备用例。离线回放与网关签收流程独立。下一步复核跨整批停采的趋势展示、设备功率与频率的质量标记及预测数据时间一致性。

## 首页与预测复核

PlantOverview.vue 通过 visit 复用原有近景。ForecastTrace.vue 由 BatchGas.vue 挂载并复用 locateSample。历史批次覆盖率、网关归档扣除、首页、除臭系统巡检为重点浏览器用例。保留原有路由与操作，改版时同时检查桌面和手机端。后续检查所有入口的权限可达性、真机帧率和现场使用反馈。

## 格栅巡检验收

打开厂区总览的巡检导航，进入粗格栅，展开格栅结构示意，切换驱动特写和栅面全景。前进两站进入细格栅，再返回全厂。检查手机视口能操作并可见未接入提示。交付目录 outputs 内有 rack 和 drive 两组截图及 station-97bb18e37abe-win310.zip。下一步应在同一设备上贯通异常记录、时间定位、趋势和复核记录，离线回放先验收，实厂映射待现场资料。
