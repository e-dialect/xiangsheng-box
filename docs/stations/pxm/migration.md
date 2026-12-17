# 兴化语记迁移与数据归属

[兴化语记](README.md)沿用乡声集盒的账户与通用页面。历史适配器负责识别既有来源、资料编号和凭据。站名、显示名和同名账号均不足以证明身份或数据归属。

[旧功能与新入口](legacy-features.md) · [待拆分清单](#pending) · [后端应用地图](../../../backend/guantou/README.md) · [平台待办](../../TODO.md)

<a id="cutover"></a>
## 切换与回退

[兴化语记切换决策草案](../../adr/0008-hinghwa-xiangsheng-cutover.md)记录单向导入、账号冲突、旧链接与会话、停写、停止条件和恢复责任。实际执行前须由维护者确认，旧站归档另行决定。

<a id="checks"></a>
## 未验收项

沿用 [`import_hinghwa_legacy`](../../../backend/guantou/guantou/management/commands/import_hinghwa_legacy.py) 调用 `SnapshotImporter`。旧库只读打开，`--dry-run --all` 在隔离目标库事务中演练后回滚。`--limit` 会跳过社区迁移和撤回核对，不能代替全量演练。正式来源导入要求停写确认和全量写入，参数校验不证明已经演练或完成审批。

- [ ] 核对来源表是否齐全。部分历史表缺失时导入器会跳过。逐项比较[旧功能清单](legacy-features.md)中的来源、目标、未关联和未公开记录，分开核对报告中的冲突与失败。基础导入器的[单元测试](../../../backend/guantou/guantou/tests_legacy_import.py)不覆盖完整快照的全部行为。
- [ ] 核对同名冲突、停用账号、重新登录和旧会话拒绝。分别检查本人、访客、地区管理员与无关账号看到的偏好、收藏、点赞、投稿、积分和证书。缺少归属证据时先隔离。
- [ ] 核对词条与实录关联。历史录音沿用经审核的当地标音，逐字拼音与实际 IPA 分开保留。不能仅因口音差异另造书面词。可播放的文件还需检查授权、可用性和撤回，链接格式合法不能代替核验。
- [ ] 按[外部资料说明](../../../backend/guantou/PUBLIC_MATERIALS.md)分别核对[词汇接入](../../../backend/guantou/lexicon/management/commands/import_hinghwa_lexicon.py)与[来源署名](../../../backend/guantou/lexicon/management/commands/credit_hinghwa_legacy.py)。保留原始与校订证据，后台真实来源和前台署名策略分开。检查分享、筛选和导出不会暴露匿名来源。无书证的投稿保留独立署名。
- [ ] 在受控验收记录中注明快照摘要、代码版本、重跑差异、恢复验证、客户端、确认人和待办。公开说明只保留脱敏结论，网页模拟不能替代微信与真机结果。

<a id="pending"></a>
## 待拆分清单

| 范围 | 当前绑定 | 接入其他方言前必须核对 |
| --- | --- | --- |
| [自测题库与报告](../../../backend/guantou/exams/views.py) | `exam_region` 检查莆仙话范围和自测开关。题库和答卷目前没有独立的多方言归属 | 为题目、答卷、报告和历史记录确定方言归属。验证跨区取卷、续答、交卷、分享和撤回，不能混用另一地区的题 |
| [正式证书](../../../backend/guantou/exams/admin.py) | PLPT 编号、历史记录与签发角色沿用既有范围。自测不会发证 | 按项目确定编号、签发、查验和撤销权限。保留旧编号与持有人访问方式，验证跨区拒绝和公开脱敏 |
| [奖励与历史互动](../../../backend/guantou/heritage/rewards.py) | 录音和文章的奖励只在莆仙话范围内发放。缺少莆仙话配置或根节点时跳过这项奖励，其他方言仍可正常审核录音。[社区接口](../../../backend/guantou/heritage/views.py)的地区判断也覆盖文章、纠错、短语及兑换 | 先确定账本、去重键、订单和公开资料的归属，分别核对迁移前后余额、点赞、授权与撤回。其他分站不能共用历史余额发奖 |
| [旧账号验证](../../../backend/guantou/user/view/hinghwa_login.py) | 迁移编号、指定来源和受信站点共同约束旧凭据验证 | 新来源单独核对标识、账号碰撞、停用状态和角色。不能用同名账号继承后台权限 |
| [听音查词](../../../backend/guantou/heritage/phone_search.py)和[合成](../../../backend/guantou/localtools/city_speech.py) | 模型文件、语音点、拼音对齐和服务检查仍有莆仙资料约束 | 为新方言提供获准的模型与读音规则，验证覆盖范围、失败处理及缺少模型时的隐藏行为 |
| [分片与地点](../../../backend/guantou/guantou/management/commands/sync_puxian_profiles_v2.py) | 大片划分、旧点对照和地名目录属于这一份材料。[口音目录](../../../backend/guantou/lexicon/accents.py)的服务端查询仍从莆仙话根节点取点 | 按新方言的实际层级提供映射，不能按同名乡镇推定口音或搬用已有分片 |

分站配置可以改变展示入口，不能改变数据归属、证书编号、签发权限和账本。语音材料的另行核对见[识别工具](../../../tools/materials/hinghwa_asr/README.md)。
