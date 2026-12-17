# 架构决策

这里记录架构选择、历史背景和替代关系。查线上行为与权限时，先看[平台架构](../platform/architecture.md)、[路由](../platform/routes.md)和[接口契约](../api/README.md)。

## 当前实现

- [0006 词条、分义、概念、录音与证据](0006-entry-sense-recording-domain.md)说明为何数据库记录独立于录音。发布约束以文首的录音审核修订为准。
- [0007 退役旧领域运行时](0007-retire-legacy-can-nameplate-runtime.md)明确旧接口、只读归档和新功能之间的边界。
- [0003 响应结构](0003-api-response-conventions.md)记录统一错误、分页与展开的设计。
- [0005 通用界面组件](0005-tdesign-ui-foundation.md)说明 TDesign 与业务组件的分工。

## 待确认的分站决策

[0008 兴化语记单向迁入乡声集盒](0008-hinghwa-xiangsheng-cutover.md)是分站切换草案。[迁移核验与待拆分清单](../stations/pxm/migration.md#checks)留在分站目录。正式切换需另行确认资料范围、回退窗口和验收记录。

## 历史决定

[0001 方言层级与读音](0001-dialect-pronunciation-model.md)和[0002 铭牌与资料主张](0002-nameplate-as-attestation.md)的对象设计由 0006、0007 取代。[0004 账号删除与匿名化](0004-core-content-retention.md)保留了旧模型的决策背景，涉及当前数据时应核对相应模型、权限和撤回流程。
