# 旧功能与新入口

[兴化语记](README.md) · [切换与回退](migration.md#cutover) · [旧版能力盘点](https://github.com/e-dialect/xiangsheng-box/issues/438)

本页按用户要做的事追踪代码。**有页面、能导入、仍有人使用**要分别核实。页面调用关系来自新旧项目的源码。旧站发布包、媒体可用性和实际访问情况还需独立核对，未找到调用也不能据此删除资料。

网页与小程序沿用平台的[页面路径](../../platform/routes.md#pages)。分站控制品牌和默认范围，读写还受[客户端开关与地区权限](../../../backend/guantou/siteconfig/stations.py)约束。下列路径均是新入口。未注册的旧路径可返回 404。

兴化语记 H5 的旧书签 `/pinyin` 和 `/PuxianExam` 仍先到找不到页面提示。本站启用相应工具且配置了资料方言时，读者可从提示页前往当前拼音方案或地方题集。入口只使用本站配置，不继承书签参数。工具下线后提示页仍可查词、回首页。两条对应关系沿用 [#724 的旧工具映射](https://github.com/e-dialect/xiangsheng-box/pull/724)；历史词条、录音编号和微信启动路径另见 [#671](https://github.com/e-dialect/xiangsheng-box/issues/671)。

旧词条书签 `/words/:id` 和只带一个 `id` 的移动网页 `/pages/words/details` 可在提示页选择「查找对应的公开词条」。只用旧编号向既有 `/entries/from-hinghwa/{legacy_id}/` 接口匿名查询。台账须将 `hinghwa-dict-backend` 的 `word_word` 唯一映射到本站可公开的现行词条。没有可用结果时保留查词和返回首页，用户已离开时忽略迟到的结果。旧文章、音乐只说明当前可用性。微信原生书签和实际迁入台账仍需单独确认。

## 从用户入口找实现

| 旧功能与用户任务 | 当前页面与调用 | 还需确认 |
| --- | --- | --- |
| 文章、留言与点赞 | [听乡音](../../../frontend/src/pages/index.vue)打开文章流，或从 [`/pages/articles/index`](../../../frontend/src/pages/articles/index.vue) 进入 [`/pages/articles/details`](../../../frontend/src/components/details/ArticleDetailBody.vue)。[录语料](../../../frontend/src/pages/recordings/components/ContributionEditor.vue)用 `/pages/recordings/create?tab=write` 写专栏。读取、投稿和评论走[社区接口](../../../backend/guantou/heritage/views.py) | 核对封面和正文媒体、回复层级、作者与点赞归属、隐藏及撤回。小程序缺少明确授权时禁止写文章和评论，分别验证开关和上级禁用 |
| 音乐与曲目播放 | 现行[路由表](../../../frontend/src/routers/pages.js)没有音乐栏目，本次不恢复。通用播放器与转码代码仍供录音使用 | 确认旧曲目、封面、授权及被文章引用的文件。移除栏目不授权删除或公开媒体 |
| 做题、看报告与查验证书 | [听乡音的挑战入口](../../../frontend/src/components/home/ListenChallenge.vue)按能力打开 `/pages/exams/index` 或 `/pages/exams/certificate`。交卷后可主动分享 `/pages/exams/report`。[自测与证书](../../platform/exams.md)有独立的接口和权限 | 题目配音、撤回、分享脱敏、旧证书号、授权签发与网页打印分别验收。完成自测不会签发正式证书 |
| 查看积分、流水与兑换 | [我](../../../frontend/src/pages/users/me/components/AccountActivity.vue)进入 [`/pages/incentives/rewards`](../../../frontend/src/pages/incentives/rewards.vue)，`mode=history` 查看收支。[`/pages/incentives/records`](../../../frontend/src/pages/incentives/records.vue)列个人互动与投稿 | 余额与累计值、历史流水和订单分开对账。验证审核奖励去重、重复兑换、商品库存和跨地区隔离 |
| 凭声音查字 | [语音查词](../../../frontend/src/pages/phonology/voice-lookup.vue)在 `/pages/phonology/voice-lookup` 按服务能力返回候选。[两地口音对比](../../../frontend/src/pages/phonology/accents.vue)用于比较已收录的说法 | 当前页面未调用旧 `/pronunciation/translate`。需独立核对参考材料与候选质量，不能用听辨挑战或口音对比代替 |

## 旧版调用线索

下表分别从旧网页的 `src/router/index.js`、旧小程序的 `src/pages` 和旧后端的应用目录定位。路径用于追查旧代码，不能据此推断现网流量或要求新站保留旧路由。

| 能力 | 旧入口与实现 | 数据、资源及核对重点 |
| --- | --- | --- |
| 文章 | 网页 `/articles` 对应 `views/Articles`，小程序 `pages/articles` 含正文、编辑与评论 | `article/models.py` 的文章封面地址、正文内资源、留言与互动分别核对可见性 |
| 音乐 | 网页 `/music` 对应 `views/Music/MusicList.vue`，另有 `components/Music/MusicAffix.vue` | `music/models.py` 的 `Music.source` 与 `cover` 是外部地址，站内可访问不代表可再发布 |
| 测验与发证 | 网页 `/PuxianExam` 和小程序 `pages/quizzes` 可查旧题。网页 `/users/certificate/:id` 由 `views/Users/Certificate.vue` 绘制证书 | `quiz/models.py` 分开定义题、卷、答卷与证书。`voice_source` 关联配音，模板为旧网页 `public/certificate.png`。两者的使用范围独立核对 |
| 奖励 | 网页 `/rewards`、`/rewards/transactions` 与 `/admin/rewards` 分别面向使用者和管理者 | 旧后端 `rewards` 区分商品、订单、称号和流水。旧网页 `src/assets/rewards.svg` 为界面素材，商品图另核 |
| AudioCompare | 网页 `/xtpTranslation` 在 `views/Translation/xtpTranslation.vue` 向 `/pronunciation/translate` 发送录音。旧后端 `word/pronunciation/views.py` 的 `translatePronunciation` 调用 `AudioCompare/main.py` 的 `audio_matcher` | 分段匹配临时音频与参考音目录，按匹配文件名在 `word.Character` 中查字。未见该处理函数保存独立评分。保留“凭声音查字”的用户任务，参考音、留存及模型授权需另核 |

## 从来源查到目标

[完整快照导入器](../../../backend/guantou/heritage/importer.py)将旧表映射到[社区模型](../../../backend/guantou/heritage/models.py)、[词条和录音模型](../../../backend/guantou/guantou/models.py)及[测评模型](../../../backend/guantou/exams/models.py)。`LegacyRow` 只保留指定字段用于内部核对。旧表名来自代码，实际有无该表和有效内容需按授权快照确认。

| 范围 | 来源与去向 | 与平台的关系及限制 |
| --- | --- | --- |
| 文章 | `article_article`、`article_comment` 及各自的 `_like_users` 关系迁入 `Article`、`ArticleComment` 和点赞关系。公开详情去除正文标签，未返回封面，旧配图另核 | 文章归属莆仙话根节点。旧词条或补词申请与文章的关联保存在 `LegacyRow`，不会自动成为词条页的文章链接 |
| 音乐 | [媒体清点](../../../backend/guantou/files/legacy_inventory.py)能识别 `music_` 前缀和音频地址。未见完整快照导入器写入曲库 | 暂无关联正式词条或录音的依据。清点文件引用不改变文件的可见性与授权 |
| 测验与证书 | [测评导入](../../../backend/guantou/exams/importer.py)将 `quiz_quiz` 和 `quiz_cert` 转为题目和证书，题目保留配音地址。旧试卷、题目关系和作答记录仅按白名单存入 `LegacyRow` | 新答卷由自测创建。旧答题历史不会自动变为可分享报告。持证人按账号台账对应，题库、答卷和签发仍有[项目约束](migration.md#pending) |
| 奖励 | `user_userinfo` 提供可用及累计积分。`rewards_transaction`、`rewards_product`、`rewards_order` 对应流水、默认下架的商品和历史订单。商品图片另核，旧称号仅留核对记录 | 不重放流水发奖，不把历史订单当新订单履约。[发奖逻辑](../../../backend/guantou/heritage/rewards.py)检查录音、文章或新增题目的审核与导入标记。仅创建词条不会触发这条奖励流程 |
| 发音比较 | [词汇与录音导入](../../../backend/guantou/guantou/legacy_import.py)从 `word_word` 和 `word_pronunciation` 建立词条、实录和关联，保留原音源地址。未见导入旧匹配参考音目录的流程 | 试听只用当前可见且有播放依据的录音。旧录音的口音和标音可以与所挂词条不同，不为比较另造书面词条 |

## 容易混淆的入口

- **个人词单与补词记录**分别处理。`word_list` 和 `word_listship` 迁入默认为私有的集盒及其词条成员，需核对所有者、排序和缺失成员。`word_application` 进入历史纠错记录，按旧词条映射关联，不作为新投稿重新送审。新建议走 [`/pages/recordings/create?tab=correct`](../../../frontend/src/pages/recordings/create.vue)。
- **地方练习题集**由 [`/pages/phonology/filter?tool=quiz`](../../../frontend/src/pages/phonology/filter.vue)读取已发布的方言和版本。它与水平自测、凭录音猜口音分别运行。还需确认题集授权与解析、正常导航可达性、分享同版本从头答题，以及下架后不会误开其他版本。
- **亲属称谓**是[官方集盒](../../../frontend/src/components/collections/CollectionBoxView.vue)的计算视图，路径为 `/pages/collections/details?preset=kinship&mode=calculator`。核对关系规则、称谓对应词条、读音和无资料时的处理，资料归属见[地方工具](../../platform/local-tools.md)。
- **日常短语**从 `website_dailyexpression` 迁入 `Expression`，由听乡音中的[短语流](../../../frontend/src/components/home/PhraseStream.vue)请求 `/heritage/expressions/`。有合成试听不代表存在同句多地实录，另核口音、录音许可与词条关联。

## 如何补齐证据

将上述代码定位与实际发布包和静态资源清单核对。实际使用情况只记录可核实的脱敏汇总，区分旧入口调用、新页面调用和仅有历史数据。找不到证据时保留“待核”，再由维护者决定各项去向。

在通用站和分站分别检查访客、作者、其他用户和授权管理员的可见范围。可从[社区测试](../../../backend/guantou/heritage/tests.py)、[测评测试](../../../backend/guantou/exams/tests.py)和[地方工具测试](../../../frontend/tests/unit/LocalTools.test.js)定位已有用例，另记网页、小程序真机和历史数据的核对结果。详见[迁移未验收项](migration.md#checks)。
