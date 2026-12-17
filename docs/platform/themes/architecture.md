# 主题实现与验证

[返回主题与装扮](README.md) · [数据、权限与运营](data-and-operations.md)

<a id="view-boundary"></a>

## 页面与视图

[主题中心](../../../frontend/src/pages/users/theme-center.vue)装配搜索和目录、最近使用、收藏、装扮总览与弹层。页面生命周期、路由参数、合并决策和业务副作用由[页面控制器](../../../frontend/src/pages/users/theme-center/controller.js)负责。[视图组件](../../../frontend/src/components/theme-center/)接收显式 props，以 emits 上报动作。共享样式限定在 `.theme-center-page` 下。

<a id="runtime"></a>

## 服务依赖

| 模块 | 职责 |
| --- | --- |
| [themeCenter.js](../../../frontend/src/services/themeCenter.js) | 兼容现有具名导出与运行时装配 |
| [theme/contracts.js](../../../frontend/src/services/theme/contracts.js)、[theme/store.js](../../../frontend/src/services/theme/store.js) | 稳定值、存储键、会话与存储失败时的回退 |
| [theme/catalog.js](../../../frontend/src/services/theme/catalog.js) | 内置和远端目录、项目状态、权益提示、标签与查询 |
| [theme/render.js](../../../frontend/src/services/theme/render.js) | 生效样式、隔离预览、按端过滤局部装扮 |
| [theme/sync.js](../../../frontend/src/services/theme/sync.js) | 启用、收藏、最近使用、覆盖开关和搭配的状态变更及同步编排 |
| [themeSchema.js](../../../frontend/src/services/themeSchema.js)、[themeApi.js](../../../frontend/src/services/themeApi.js)、[themeFault.js](../../../frontend/src/services/themeFault.js) | 数据转换、样式解析、HTTP、目录缓存、离线队列与账号隔离 |

[themeRuntime.js](../../../frontend/src/services/themeRuntime.js)只保存经校验的适配器。目录与渲染通过 `catalogPort.js`、`renderPort.js` 提供窄接口，使同步逻辑可以独立测试。新增功能保持静态依赖无环，运行时适配器避免领域模块反向引用。

<a id="rendering"></a>

## 样式、预览与故障回退

设计样式使用 [tokens.scss](../../../frontend/src/styles/tokens.scss) 和主题解析支持的样式值。预览以复制的主题和部件配置计算隔离变量。实际渲染组合全局主题与仍有效、当前端支持的部件。打开覆盖开关后，渲染忽略局部装扮层，存储中的选择仍可编辑与恢复。解析或存储异常时保留可用配置，必要时回退到默认样式。

目录列表包含卡片元数据，远端详情提供样式。前端分别读取主题和局部装扮分页，再与内置目录合并。目录版本变化时更新目录缓存并清除已解析的旧样式；单个目录请求失败时可保留仍可用的目录数据。优化目录时分别比较首屏入口和主题路由的产物，使用相同锁文件、构建参数与浏览器条件。

<a id="sync"></a>

## 同步与账号边界

- 游客的配置在本机。登录检测到游客快照时，由合并弹层选择云端、本机或合并，避免静默覆盖。
- 登录后，客户端合并主题配置更新，按会话写入云端队列。拉取时先尝试提交本次会话待同步的配置；恢复网络时可重试，失败时保留待提交快照。收藏和搭配通过各自接口对齐。
- 同步按账号与令牌判断会话是否仍有效。退出或切换账号会清除上一会话的主题状态，异步返回在填充数据前再次检查会话。保留已存在的持久键和 API 字段，修改含义时同时处理旧快照。

<a id="verification"></a>

## 验证

开发依赖和本地服务见[仓库 README](../../../README.md)。在前端目录运行下列命令；浏览器用例需要已启动的本地 H5 和后端。默认 H5 地址为 `http://localhost:8181`，非默认地址可设 `E2E_BASE_URL`。

```bash
yarn test:unit ThemeDependencyGraph ThemeDomainBoundary ThemeCenterViewBoundary ThemeCenterViews ThemeCatalogDomain ThemeRenderDomain ThemeStoreDomain ThemeSyncDomain themeApi themeFault themeSchema themeAnalytics
yarn test:e2e:h5 tests/e2e/theme-filter-hierarchy.spec.js tests/e2e/theme-preview-close-actions.spec.js tests/e2e/theme-share-actions.spec.js --workers=1
yarn build:h5:checked
yarn build:mp-weixin:checked
```

- 边界单测覆盖依赖图、适配器注册和恢复、视图装配、样式作用域。目录、渲染、存储、同步和接口测试覆盖筛选、权限、覆盖开关、离线与账号切换。
- H5 还可用 [账户入口](../../../frontend/tests/e2e/account-ui.spec.js)、[主题按钮](../../../frontend/tests/e2e/theme-icon-actions.spec.js)、[首页主题应用](../../../frontend/tests/e2e/theme-home-consumption.spec.js)和[视觉巡检](../../../frontend/tests/e2e/v2-visual-regression.spec.js)覆盖主题中心导航、按钮对比度、溢出、控制台与明暗截图。
- 历史构建体积和时延结果由原改造提交留档。当前报告应标明构建条件、设备、视口和重复次数。
