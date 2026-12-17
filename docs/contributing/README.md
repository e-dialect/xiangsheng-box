# 贡献者上手指南

第一次参与可以从[产品设计](../platform/product.md)选择一个具体任务，按[本地开发指南](../platform/development.md)跑起来。用[路由对照表](../platform/routes.md)找到页面与接口，涉及资料结构时先读[架构说明](../platform/architecture.md)和[词条与录音的关系](../adr/0006-entry-sense-recording-domain.md)。共用功能写入平台文档，地方材料和接入差异写入[分站文档](../stations/README.md)。

## 先理解四个任务

- 听：浏览真实录音并进入词条。
- 查：以词条为主结果，区分同形异读异义。
- 录：让不会写专业词条的母语者也能用最少信息提交。
- 我：管理资料、关注收藏、贡献履历、授权与隐私。

新功能使用 Entry / Recording V2 术语。不要新增 Can、Nameplate、Flavor、Package、
Shelf 等旧领域接口或页面；“罐头、盒子”可以是品牌意象，但不是数据模型名称。

## 推荐工作方式

实现任务必须以 Leaf Work Package 形式建立；Tracking / Epic 用于范围、依赖和决策汇总，其 Assignee 对拆分、风险、证据和 Gate 负责，不表示亲自完成全部实现。使用 AI 协助时必须遵循 [`ai.md`](ai.md)。Dialect Experience 与 Dialect Commons 是协作 Track，不构成目录或代码所有权边界。

1. 从用户任务和验收条件开始，确认普通母语者无需专业知识也能完成。
2. 后端先补模型或接口测试，再实现最小领域变化；只新增 forward migration。
3. 前端复用现有页面壳、基础组件、语义导航和 service，不在页面散落请求。
4. 地区选择必须允许停在父节点，普通页面不显示内部限定码。
5. 保留用户原话和来源证据；不要用支持数、积分或 AI 自动裁定语言事实。
6. 运行与风险相称的后端、前端、H5 和微信构建验证。

提交信息遵循 Conventional Commits。每个阶段使用独立分支和 PR，检查全绿后 squash
merge，保证进入 main 的每个提交都是完整可运行的状态。
