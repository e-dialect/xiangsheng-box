# 从 URL 找到实现

[浏览器页面](#pages)与[后端 API](#api)各自有一套路由。比如 `/pages/entries/details?id=<id>` 打开页面，页面请求 `/entries/<id>/` 读取记录。换成分站域名时，两条路径都沿用原来的实现。

<a id="pages"></a>
## 网页和小程序

1. 去掉协议、主机、H5 挂载前缀、查询参数和片段。网页根路径 `/` 对应 [pages.json](../../frontend/src/pages.json) 中的第一个页面。
2. 对照 `/pages/<路径>` 打开 `frontend/src/pages/<路径>.vue`。微信分包用 `root` 和包内 `path` 拼出相同的路径。下表的 URL 可直接跳到源码。
3. [命名路径](../../frontend/src/routers/pages.js)提供导航常量和宽屏详情目标。[跳转服务](../../frontend/src/services/navigation.js)负责参数编码与页面栈。[分享](sharing.md)和[登录续接](auth.md)分别过滤允许的参数。
4. 页面内的选项卡、详情分栏、`components/` 和 `services/` 不增加路由。词条、录音、文章和集盒的详情页面转交给[共享正文](../../frontend/src/components/details/README.md)。历史链接未注册时按 404 处理，不按相同数字编号猜测新资源。

| 页面路径与源码 | 导航名 | 页面 |
| --- | --- | --- |
| [`/pages/index`](../../frontend/src/pages/index.vue) | `home` | 听乡音 |
| [`/pages/search`](../../frontend/src/pages/search.vue) | `search` | 查词条 |
| [`/pages/entries/details`](../../frontend/src/pages/entries/details.vue) | `entryDetail` | 词条详情 |
| [`/pages/collections/index`](../../frontend/src/pages/collections/index.vue) | `collections` | 集盒目录 |
| [`/pages/collections/details`](../../frontend/src/pages/collections/details.vue) | `collectionDetail` | 集盒详情 |
| [`/pages/users/me`](../../frontend/src/pages/users/me.vue) | `mine` | 我的账户 |
| [`/pages/users/onboarding`](../../frontend/src/pages/users/onboarding.vue) | `onboarding` | 首次设置 |
| [`/pages/users/recommend-follow`](../../frontend/src/pages/users/recommend-follow.vue) | `recommendFollow` | 推荐关注 |
| [`/pages/users/details`](../../frontend/src/pages/users/details.vue) | `userDetail` | 公开用户页 |
| [`/pages/users/contributions`](../../frontend/src/pages/users/contributions.vue) | `contributionHistory` | 贡献历史 |
| [`/pages/users/bookmarks`](../../frontend/src/pages/users/bookmarks.vue) | `entryBookmarks` | 收藏词条 |
| [`/pages/error/not-found`](../../frontend/src/pages/error/not-found.vue) | `notFound` | 找不到页面 |
| [`/pages/users/theme-center`](../../frontend/src/pages/users/theme-center.vue) | `themeCenter` | 主题中心 |
| [`/pages/users/theme-dress`](../../frontend/src/pages/users/theme-dress.vue) | `themeDress` | 装扮 |
| [`/pages/users/theme-acquire`](../../frontend/src/pages/users/theme-acquire.vue) | `themeAcquire` | 获取外观 |
| [`/pages/users/theme-member`](../../frontend/src/pages/users/theme-member.vue) | `themeMember` | 会员页 |
| [`/pages/users/theme-event`](../../frontend/src/pages/users/theme-event.vue) | `themeEvent` | 活动页 |
| [`/pages/media/index`](../../frontend/src/pages/media/index.vue) | `media` | 我的文件 |
| [`/pages/circles/index`](../../frontend/src/pages/circles/index.vue) | `circleList` | 方言圈目录 |
| [`/pages/circles/details`](../../frontend/src/pages/circles/details.vue) | `circleDetail` | 方言圈详情 |
| [`/pages/users/settings/appearance`](../../frontend/src/pages/users/settings/appearance.vue) | `appearanceSettings` | 外观设置 |
| [`/pages/users/settings/information`](../../frontend/src/pages/users/settings/information.vue) | `userInformation` | 账户资料 |
| [`/pages/users/settings/username`](../../frontend/src/pages/users/settings/username.vue) | `userUsername` | 用户名 |
| [`/pages/users/settings/nickname`](../../frontend/src/pages/users/settings/nickname.vue) | `userNickname` | 昵称 |
| [`/pages/users/settings/email`](../../frontend/src/pages/users/settings/email.vue) | `userEmail` | 邮箱 |
| [`/pages/users/settings/password`](../../frontend/src/pages/users/settings/password.vue) | `userPassword` | 密码 |
| [`/pages/users/settings/telephone`](../../frontend/src/pages/users/settings/telephone.vue) | `userPhone` | 手机号 |
| [`/pages/articles/index`](../../frontend/src/pages/articles/index.vue) | `articles` | 文章 |
| [`/pages/articles/details`](../../frontend/src/pages/articles/details.vue) | `articleDetail` | 文章详情 |
| [`/pages/incentives/rewards`](../../frontend/src/pages/incentives/rewards.vue) | `rewards` | 积分与兑换 |
| [`/pages/incentives/records`](../../frontend/src/pages/incentives/records.vue) | `records` | 我的记录 |
| [`/pages/login/login`](../../frontend/src/pages/login/login.vue) | `login` | 登录 |
| [`/pages/login/wechat-confirm`](../../frontend/src/pages/login/wechat-confirm.vue) | `wechatConfirm` | 微信确认 |
| [`/pages/login/register`](../../frontend/src/pages/login/register.vue) | `loginRegister` | 注册 |
| [`/pages/login/register/wechat`](../../frontend/src/pages/login/register/wechat.vue) | `loginWechatRegister` | 微信注册 |
| [`/pages/login/forget`](../../frontend/src/pages/login/forget.vue) | `loginForget` | 找回密码 |
| [`/pages/phonology/characters`](../../frontend/src/pages/phonology/characters.vue) | `characterReadings` | 逐字注音 |
| [`/pages/phonology/filter`](../../frontend/src/pages/phonology/filter.vue) | `phonologyFilter` | 按音查字与地方工具 |
| [`/pages/phonology/voice-lookup`](../../frontend/src/pages/phonology/voice-lookup.vue) | `voiceLookup` | 听音找字 |
| [`/pages/phonology/accents`](../../frontend/src/pages/phonology/accents.vue) | `accents` | 口音对比 |
| [`/pages/phonology/synthesizer`](../../frontend/src/pages/phonology/synthesizer.vue) | `synthesizer` | 合成试读 |
| [`/pages/exams/index`](../../frontend/src/pages/exams/index.vue) | `exams` | 水平自测 |
| [`/pages/exams/report`](../../frontend/src/pages/exams/report.vue) | `examReport` | 公开成绩 |
| [`/pages/exams/certificate`](../../frontend/src/pages/exams/certificate.vue) | `examCertificate` | 证书查验 |
| [`/pages/concepts/index`](../../frontend/src/pages/concepts/index.vue) | `concepts` | 概念索引 |
| [`/pages/concepts/details`](../../frontend/src/pages/concepts/details.vue) | `conceptDetail` | 各地说法 |
| [`/pages/concepts/word`](../../frontend/src/pages/concepts/word.vue) | `writtenForm` | 词形与读音 |
| [`/pages/concepts/atlas`](../../frontend/src/pages/concepts/atlas.vue) | `dialectAtlas` | 地区地图 |
| [`/pages/recordings/index`](../../frontend/src/pages/recordings/index.vue) | `contributionHub` | 题卡快录与同乡核音 |
| [`/pages/recordings/create`](../../frontend/src/pages/recordings/create.vue) | `record` | 录语料 |
| [`/pages/recordings/details`](../../frontend/src/pages/recordings/details.vue) | `recordingDetail` | 录音详情 |
| [`/pages/recordings/drafts`](../../frontend/src/pages/recordings/drafts.vue) | `recordingDrafts` | 草稿 |
| [`/pages/mails/index`](../../frontend/src/pages/mails/index.vue) | `mails` | 站内信 |
| [`/pages/mails/details`](../../frontend/src/pages/mails/details.vue) | `mailDetail` | 消息详情 |
| [`/pages/mails/send`](../../frontend/src/pages/mails/send.vue) | `mailSend` | 发消息 |
| [`/pages/curation/index`](../../frontend/src/pages/curation/index.vue) | `curationWorkbench` | 整理任务 |
| [`/pages/curation/suggestions`](../../frontend/src/pages/curation/suggestions.vue) | `suggestionReview` | 审核词条与文白读建议 |
| [`/pages/curation/entry-review`](../../frontend/src/pages/curation/entry-review.vue) | `entryReview` | 审阅词条 |
| [`/pages/curation/action-detail`](../../frontend/src/pages/curation/action-detail.vue) | `curationActionDetail` | 整理记录 |
| [`/pages/curation/signals`](../../frontend/src/pages/curation/signals.vue) | `signalReview` | 核对乡音反馈分歧 |
| [`/pages/curation/apply`](../../frontend/src/pages/curation/apply.vue) | `curatorApplication` | 申请整理权限 |

<a id="api"></a>
## 后端 API

应用职责见[后端地图](../../backend/guantou/README.md)。路由入口为 [config/urls.py](../../backend/guantou/config/urls.py)。按下表进入子模块，再查看视图和权限检查。Django 应用名称保留既有模型和迁移标识，URL 前缀决定实际请求地址。

| URL 前缀或资源 | 路由实现 |
| --- | --- |
| `/entries/`、`/entry-senses/`、`/writing-forms/`、`/concepts/`、`/pronunciation-variants/` | [guantou/urls/entries.py](../../backend/guantou/guantou/urls/entries.py) |
| `/recordings/`、`/recording-entry-links/`、`/usage-attestations/`、`/evidence-records/` | [guantou/urls/recordings.py](../../backend/guantou/guantou/urls/recordings.py) |
| `/usage-signals/` | [主资源注册](../../backend/guantou/guantou/urls/__init__.py) · [个人反馈与公开聚合](../../backend/guantou/guantou/usage_signals.py) |
| `/curation/`、`/curator-grants/`、`/curator-applications/` | [guantou/urls/curation.py](../../backend/guantou/guantou/urls/curation.py) |
| `/dialects/`、`/circles/`、`/collections/`、词条与录音评论、`/contributions/me/` | [主资源注册](../../backend/guantou/guantou/urls/__init__.py) |
| `/lexicon/` 下的查词、口音、地图与能力查询 | [lexicon/urls/lookup.py](../../backend/guantou/lexicon/urls/lookup.py) |
| `/lexicon/sources/`、`/lexicon/topics/` | [lexicon/urls/catalogue.py](../../backend/guantou/lexicon/urls/catalogue.py) |
| `/concepts/<id>/` 下的说法、对比、关系与推荐，`/entries/<id>/relations/` | [概念扩展](../../backend/guantou/lexicon/urls/concepts.py) · [挂载顺序](../../backend/guantou/lexicon/urls/__init__.py) |
| `/users`、`/login` 及共用账户操作 | [账户挂载](../../backend/guantou/user/urls/__init__.py) · [共用操作](../../backend/guantou/user/urls/accounts.py) |
| `/login/wechat/bridge/…`、历史验证适配 | [user/urls/login.py](../../backend/guantou/user/urls/login.py) |
| `/files`、`/files/`、`/files/assets/` | [上传入口](../../backend/guantou/files/urls/__init__.py) · [受控资产](../../backend/guantou/files/urls/assets.py) |
| `/files/recording-media/…` 与文件键 | [files/urls/downloads.py](../../backend/guantou/files/urls/downloads.py) |
| `/site-settings/`、`/product-events/`、`/users/theme/` | [站点](../../backend/guantou/siteconfig/urls.py) · [事件](../../backend/guantou/productanalytics/urls.py) · [主题](../../backend/guantou/themes/urls.py) |
| `/local-tools/`、`/exams/`、`/heritage/` | [资料工具](../../backend/guantou/localtools/urls.py) · [自测与证书](../../backend/guantou/exams/urls.py) · [历史业务适配](../../backend/guantou/heritage/urls.py) |
| `/announcements`、`/notifications`、`/admin/` | [公告](../../backend/guantou/announcements/urls.py) · [通知](../../backend/guantou/inbox/urls.py) · [后台](admin.md) |

部分账户与文件接口的尾斜杠约定不同，请按注册路径调用。调整前后分别核对 URL 匹配、反向解析和默认参数，尤其要保留具体文件路由在通用文件键之前的顺序。参阅[后端路由回归](../../backend/guantou/config/test_urls.py)和[公开契约](../api/README.md)。
