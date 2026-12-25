# 单厂数字孪生技术选型

当前采用 Vue、Three.js 和本地服务。首站先验证浏览器巡检、手机访问和离线安装。三维仿真与网关读数必须明确区分。模型只通过工艺单元编号和授权测点台账建立关联。

|技术|决定与验证条件|
|---|---|
|[Three.js](https://threejs.org/docs/pages/GLTFLoader.html)|保留现有场景。建议新增设备按 GLB 交付，核对单位、轴向、材质、设备编号和不同视距下的细节。先在真实手机测首屏时间、内存和帧率，再增加光影效果。|
|Revit、Blender、QGIS、实景重建|按现场资料选用。BIM 模型先脱敏并简化，保留资产编号。管线有坐标时才接入 GIS。没有测绘资料的单元继续标为示意。|
|[CesiumJS](https://cesium.com/platform/cesiumjs/)|跨厂、管网或流域确有地理坐标和分层地形需求时单独引入地图入口。|
|[Unity Web](https://docs.unity3d.com/6000.0/Documentation/Manual/webgl-browsercompatibility.html)|精细拆装、培训或 VR 有需求时独立原型验证。现有网页交互已覆盖巡检操作，不迁移主系统。|
|[UE 像素流送](https://dev.epicgames.com/documentation/en-us/unreal-engine/pixel-streaming-in-unreal-engine)|有独立展厅、渲染服务器和网络预算时再评估。首站离线包保留本地浏览器渲染。|
|[OPC UA](https://reference.opcfoundation.org/specs/OPC-10000-1/5.3) 与 [MQTT](https://mqtt.org/faq/)|按厂方已开放的协议选一种。已实现 MQTT 只读订阅和本地顺序缓存，见 MQTT.md。OPC UA 待现场协议确认。尚未连接现场协议服务器。|
|时序库、Redis、关系库|当前单站沿用 SQLite。按日增量、写入延迟、并发读和恢复时间实测后再决定是否迁移。缓存不可代替可审计的原始记录。|

三维定位按台账的 unit_id 找到工艺单元，以 tag 区分同单元仪表。当前场景没有厂方测绘坐标，不能据此确认传感器的具体安装位置。合成数据只能演练，不可据此发控制指令。
