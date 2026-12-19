# 单站发布与复验

在独立试点副本安装 backend/requirements.txt 和前端锁文件依赖（frontend 目录执行 npm.cmd ci）。按 [恢复](RECOVERY.md) 和 [账号](ACCESS.md) 说明准备独立数据目录、账号和网关。构建机在 backend 目录执行 python -m app.release。在同一版本中保留 frontend/station-build/release.json 及其 directory 指向的资源目录。运行时无需启动 Vite。

在 backend 目录执行以下命令。浏览器访问 http://127.0.0.1:8000/3d 。跨机器使用前必须另行配置现场 HTTPS 和访问范围。

```powershell
python -m uvicorn app.station:app --host 127.0.0.1 --port 8000 --workers 1
```

检查 /api/access/status 返回 required 为 true，release 与登录页右下方版本、构建输出相同。校验覆盖构建静态文件与 backend/app 和 GitHub 下的 Python 源码，不覆盖 Python 依赖、环境配置、数据库、现场数据质量或采集器状态。摘要只用于匹配文件，不能替代发布签名。静态资源是公开文件，严禁夹带厂站资料。后端权限仍由 app.pilot 管理。单独部署的 API 无此版本标识。

每次构建使用独立目录，校验成功后切换清单。保留上版完整副本，切换和回退时停服并核对数据兼容性，按恢复说明备份。不要原地修改运行中的文件。清单或源文件不符时重新部署匹配的整套副本。每次构建保留旧目录，定期在停机确认无引用后清理。

根目录执行 python backend/research/station_check.py 会构建并使用临时合成账号、独立目录、5174 端口和 Chrome，验证登录、角色权限、事件处置、刷新失效及管理员进入三维页面。限开发副本。登录页适配窄屏，完整工作台仍面向桌面。

因子库由管理接口和核算对象共享，旧模块另建计算对象时也遵循 WATER_DATA_DIR。启动时缓存的参数更新后须重启并核对。不要自动合并旧工作目录中的同名数据库。
