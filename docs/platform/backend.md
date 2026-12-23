# 后端开发指南

用[后端应用地图](../../backend/guantou/README.md)按功能寻找实现。已知地址时，从[请求路径](routes.md#api)进入对应的 URL 模块。

## 活动领域

`guantou` app 的公开事实来源是 Entry / Recording V2：`Entry`、`EntrySense`、
`WritingForm`、`Concept`、`PronunciationVariant`、`Recording`、
`RecordingEntryLink`、`EvidenceRecord`、`UsageAttestation` 和整理治理模型。

旧 Can、Nameplate、Flavor、Package、Pronunciation、Shelf、Post、Comment 模型和历史
migration 只用于数据归档与迁移回溯。不要为它们新增 router、view、serializer、service
或写入流程，也不要从 V2 代码导入旧的自动权重选主逻辑。

## 接口与权限

词条和录音等核心资源由 [guantou/urls](../../backend/guantou/guantou/urls/__init__.py) 注册。其他模块按[实际 URL 前缀](routes.md#api)挂载。访客可读取公开内容，投稿与整理须登录。自测等允许匿名提交的接口有独立的凭据和访问规则。对象贡献者可维护自己的初稿，词条整理员维护词条结构，地区整理员维护授权
地区范围内的读音、录音和关联。重要整理操作写入 `CurationAction` 前后快照和理由。

`EvidenceRecord` 是不可覆写证据；修订结构化字段不能修改原文。用户删除后核心资料通过
`SET_NULL` 匿名保留。`EntryBookmark` 是私有阅读清单，不参与排序、审核或权威计算。

## 多写法与字源审校

在 Django 管理后台的词条页，由有词条整理权限的编辑在无分站范围限制时逐条维护「人工核验性质」和「公开考证依据」。留空表示未定性。来源明确提出的多种本字说可分别选择「拟测本字·存疑」。同一字面在其他词条上不继承结论。旧站字表和释义字面只作复核线索，公开接口不返回审校线索。

主展示先看已整理的主写关系，再优先选完整写法、采用来源较多的写法。没有获审定的词典优先表时各书平权。可在 Django 设置 `ORTHOGRAPHY_SOURCE_PRIORITY` 中按顺序指定书目代码，仅用于平票。继续平票时按字库覆盖风险、原主写和关系编号稳定选择。词典来源取公开的原写法，录音只计入明确绑定该写法、当前可公开播放的词录音。缺少可核对的关联时计零。

迁移只增加字段、更新默认选项和约束新共用字面。带旧库编号和独立语言标签的历史记录保留原 ID。回退前备份新增的核验字段，反向迁移会移除这些列。任何整词归并都需另行[逐条复核并在合成库演练](orthography-merge.md)。

## 方言与查询

方言用稳定数据库 ID 关联。父节点允许作为真实的宽泛范围；默认查询精确匹配，只有明确
的 `dialect_scope=subtree` 才展开后代。页面优先展示自然名称与路径标签。资料匹配、站点范围和工具使用真实编号或限定码，避免同名误配。

词条查询同时指定 `source_type` 和 `source` 时，来源类型与出处文字必须匹配同一条
证据；单独使用任一条件仍可查询。自由关键词保持跨字段检索，不要求与来源筛选
命中同一条证据。

## 应用边界

账户在 `user`，公告在 `announcements`，站点配置在 `siteconfig`，文件在 `files`，通知在
`inbox`，审计在 `audit`，装扮在 `themes`，产品事件在 `productanalytics`。复杂跨模型
操作放在 service 层并使用事务。标准业务异常返回 `{ message, code, data, request_id }`。

## 迁移与验证

只新增 forward migration，不修改已发布 migration。旧库 importer 必须只读来源、可重复
执行且不重复创建 V2 数据。后端变更至少运行 `make backend-check` 和
`make api-contract-check`。
