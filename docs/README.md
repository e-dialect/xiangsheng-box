# 乡声集盒文档

乡声集盒是一套服务。用户可以从通用站进入，也可以从有本地品牌的分站进入。**兴化语记是莆仙话的入口**。新增方言时先接入资料，有独立品牌、域名或小程序需求时再登记分站。

| 我想做什么 | 从这里开始 |
| --- | --- |
| 看明白“听、查、录、我” | [产品设计](platform/product.md) · [查词与读音](platform/reading.md) |
| 在本地启动或排错 | [开发环境](platform/development.md) · [测试](platform/testing.md) · [部署](platform/deployment.md) |
| 从网页或小程序 URL 找源文件 | [路由对照](platform/routes.md) · [前端](platform/frontend.md) · [后端](platform/backend.md) |
| 增加一种方言 | [口音与地点](platform/dialects.md) · [资料与工具](platform/local-tools.md) |
| 开设独立入口 | [分站配置](stations/README.md) · [构建导出](stations/build.md) · [兴化语记示例](stations/pxm/README.md) |
| 查权限、来源或录音治理 | [整理与审核](platform/curation.md) · [工作台](platform/admin.md) · [身份和审计](platform/auth.md) |
| 认领或审阅工作 | [贡献指南](contributing/README.md) · [工作包](contributing/work-packages.md) · [产品路线](roadmap/README.md) |

## 在源码旁查说明

- [从页面找到分包](../frontend/src/pages/README.md) · [前端共享服务](../frontend/src/services/README.md) · [读音与释义](../frontend/src/components/lexicon/README.md) · [录音和草稿](../frontend/src/pages/recordings/README.md)
- [后端应用地图](../backend/guantou/README.md) · [查询与图谱](../backend/guantou/lexicon/README.md) · [访问媒体](../backend/guantou/files/README.md) · [配置分站](../backend/guantou/siteconfig/README.md)
- [构建入口](../frontend/build/README.md) · [资料工具](../tools/materials/README.md) · [已知待办](TODO.md)

## 文档放在哪里

- [平台](platform/README.md)记录可复用的行为、界面和工程边界。一个功能即使暂时只有一套资料，也在这里说明通用流程。
- [分站](stations/README.md)记录如何登记入口。每个站点以清单中的标识命名子目录，只写差异、已有材料、来源和迁移约束。
- [接口](api/README.md)记录公开契约的覆盖范围。[架构决策](adr/README.md)保留设计取舍和替代关系。
- 靠近代码的 README 说明调用顺序、修改边界和常见故障。使用相对链接。经常被引用的章节可用固定的锚点，例如[待拆分清单](stations/pxm/migration.md#pending)，改标题时保留锚点。需要知道数量或限值时，给出查询方法或配置入口。已知缺口维护在[待办](TODO.md)。
- [路线图](roadmap/README.md)中列的是目标。发布状态以对应提交和环境的验收结果为准。已失效的线框图、单次排障记录和迁移前页面清单可从 Git 历史查找。
