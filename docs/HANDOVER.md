# 开发交接

项目 G:\Projects\test-system2.0，分支 feature/light-transparent-theme。先看 README.md 和 PROGRESS.md。旧版边界见 virtual_plant_v2_1/known-limitations.md。

项目根运行 python -m pytest -q。在 frontend 运行 npm.cmd run dev 可启动本地前后端，访问 /3d，在图层与动画中切换。验证命令 npm.cmd test、npm.cmd run build、npm.cmd run test:e2e -- virtual-plant-v2-1。V2.1 测试截图改至 frontend/test-results/virtual-plant。

接口改动：SensorState.sampled_at 表示最后一次采样时间，空值表示没有已知时间。上传记录从 backend/app/simulation/replay.py 进入 virtualPlant.ts 和 VirtualPlantScene.vue。沿用值不能当成新观测建模。回放保留各独立测点的最后观测。

backend/app/forecast.py 通过子进程调用旧模型。仅在独立验证 TensorFlow 环境后设置 WATER_LSTM_ENABLED=1 重启。旧模型工作目录为仓库根，未验证真实训练、模型权重加载或精度，尚无多厂隔离。默认使用持平基线。不得将结果用于自动控制。当前只用于本地开发。

## 数据接入与核算

按工艺单元、指标、设备、位置、原始点位分开。长表请提供测点和测点位置，宽表默认采用列名。多测点无默认代表值，单元层显示测点计数，在采样记录中查看明细。旧记录不能反推缺失的源单位与标识。单出口接口见 [试算说明](GAS_RATE.md)。

后续开发使用 G 盘，origin 指向 https://github.com/UNVERSIA/test-system2.0.git 。迁移前副本不再同步。G 盘卷有修复警告，运行数据与私有配置必须另有可靠备份。
