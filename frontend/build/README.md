# 查找构建期的问题

从 [Vite 配置](../vite.config.mjs)看插件注册顺序。普通开发构建和[按地区导出](../scripts/build-station.mjs)共用这些插件。地区导出还会在临时目录写入标题、挂载路径与小程序标识。

| 现象 | 看哪里 | 先核对什么 |
| --- | --- | --- |
| 网页首次打开时品牌不对 | [publicStations.mjs](publicStations.mjs) | 固定版看 `VITE_BOX_STATION`，共享网页看[清单](../profiles/stations.json)中的 H5 主机名。运行时再查[站点配置](../src/services/productProfile.js) |
| 刷新深层路径后出现找不到页面 | [h5NotFoundRoutePlugin.mjs](h5NotFoundRoutePlugin.mjs) | 先确认服务器将前端路径交回网页入口，再查[页面注册](../src/pages.json)与 H5 挂载前缀。兜底页不能恢复未注册路径 |
| 小程序编译 SCSS 报 `render is not a function` | [miniSass.mjs](miniSass.mjs) | UniApp 5.39 的小程序插件调用了 Sass 2 已移除的接口。升级 UniApp 后先停用适配层，在微信和小红书上验证别名、资源路径、条件样式与两个 checked 构建，再决定是否移除。H5 直接使用 Vite |
| 小程序图标在开发时正常，打包后缺失 | [miniIconStyles.mjs](miniIconStyles.mjs) | 检查名称是否能从源代码和依赖中识别，尤其是运行时拼接出的名称。核对编译产物中的图标样式 |

客户端的公开站点索引只收录展示需要的字段。接入新站时用[隔离测试](../tests/unit/publicStations.test.js)核对固定版和通用版，再查看[构建产物说明](../../docs/stations/build.md)。
