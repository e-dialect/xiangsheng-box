# 从页面现象找共享服务

## 分站名称、浏览范围或工具入口有误

- 站名与默认方言从 [productProfile.js](productProfile.js) 查起。比较页面启动时的注册配置和 `loadProductProfile` 返回的资料。固定版还要核对[构建时公开的字段](../../build/publicStations.mjs)。
- 查词范围看 [browsingContext.js](browsingContext.js) 的 `lookupCode`。用户主动选择优先，未选时用分站默认范围。`browsingCode` 仅供站内浏览和工具使用。读音排序另看 [primaryAccent](../utils/readingPreference.js)，口音偏好不应缩小查词范围。
- 工具缺失时，在 [dialectCapabilities.js](dialectCapabilities.js) 查看当前方言的 `ready`、`failed` 和能力标志，再核对 [localTools.js](localTools.js) 返回的资料与 `enabledLocalTools` 的筛选。若入口可见却无法投稿，再查 [capabilities.js](capabilities.js) 中的客户端限制和后台开关。实际授权由服务端校验。

## 登录后回错页面，或编辑内容消失

从 [requireAuth](authGuard.js) 记录的操作和上下文入手。[authJourney.js](authJourney.js) 分别处理完成登录的目的地与取消登录的退路。[login.js](login.js) 在登录成功后交还待办，编辑页调用 `takeResumedEditor` 取回对应内容。录音等投稿恢复后仍由用户确认提交。

如果只有刷新后找不到录音，继续查[本机草稿与音频](../pages/recordings/README.md)。如果只有分栏返回异常，查[页面跳转](../pages/README.md)。

[平台能力](../../../docs/platform/capabilities.md) · [身份与授权](../../../docs/platform/auth.md) · [地区适配待办](../../../docs/stations/pxm/migration.md#pending)
