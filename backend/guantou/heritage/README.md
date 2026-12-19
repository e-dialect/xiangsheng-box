# 社区、历史记录和听音查词

从 [heritage 路由](urls.py) 查看当前可用入口。文章和评论、纠错、短语、积分与兑换主要在 [views.py](views.py)。检查数据归属先看 `region`，排查投稿权限再看 `write` 和[平台开关](../siteconfig/stations.py)。

- **自己的记录缺失**　[个人记录](mine.py)按账户组织历史内容。[历史导入](importer.py)负责来源映射。个人投稿汇总另见 [MyContributionHistoryView](../guantou/v2_views.py)，[整理日志](../guantou/v2_history.py)按用户权限筛选。
- **审核后积分没有变化**　[credit_publication](rewards.py)核对审核者、投稿人、对象状态和历史导入标记，并按来源键防止重复入账。积分流水和兑换订单见[模型](models.py)。重试前先核对流水，避免手工重复记账。
- **听音找字没有候选**　从 [translate](translation.py) 核对请求模式和方言范围，沿 [phone_search.py](phone_search.py) 查模型可用性与候选排序，再到 [phone_engine.py](phone_engine.py) 查音频处理。文字转声音的流程见[地方工具](../localtools/README.md)。

现有业务仍使用特定地区的资料和账本。接入其他方言前先看[待拆分清单](../../../docs/stations/pxm/migration.md#pending)。

[社区用例](tests.py) · [平台能力](../../../docs/platform/capabilities.md) · [返回后端应用地图](../README.md)
