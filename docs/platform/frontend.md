# 前端开发

[手机号登录](https://github.com/e-dialect/xiangsheng-box/issues/161)仅在显式演示响应展示测试码，正式短信与构建开关见[部署说明](sms.md)。

同一套 [Uni-App 源码](../../frontend/src)服务所有入口。先从[路由表](routes.md)找页面，品牌和默认范围由[站点配置](../stations/README.md)提供。

[听页补录](https://github.com/e-dialect/xiangsheng-box/pull/808)在短屏上会增加抽屉高度，避免提交栏挡住录音按钮。双栏模式下，申请麦克风时停止示范音，结束录音后恢复左栏操作。录制或等待片段生成时不能改选文件。

按问题进入模块说明，从[页面跳转](../../frontend/src/pages/README.md)、[服务与登录](../../frontend/src/services/README.md)、[读音归组](../../frontend/src/components/lexicon/README.md)、[录音草稿](../../frontend/src/pages/recordings/README.md)或[构建插件](../../frontend/build/README.md)开始。

[小程序分享与站点导出（PR #871）](https://github.com/e-dialect/xiangsheng-box/pull/871)使用各平台编译后的页面回调。QQ 通过启动参数恢复公开页面，自测成绩仅传用户主动开放的报告 ID，撤回后分享回到自测入口。小红书分站需要[独立的 API 域名](../stations/build.md#小红书分站)。

[小红书手机号授权](sms.md#小红书手机号授权)是 [#871](https://github.com/e-dialect/xiangsheng-box/pull/871) 的独立后续。仅 MP-XHS 在单独启用时显示，拒绝授权不触发快捷注册。

## 目录跟随 URL

以 `/pages/recordings/details?id=<id>` 为例，移除部署前缀、查询和片段后，页面在 [pages/recordings/details.vue](../../frontend/src/pages/recordings/details.vue)。录音详情和切换条由[共享详情组件](../../frontend/src/components/details/README.md)渲染。投稿编辑器属于[录制页面](../../frontend/src/pages/recordings/components/)，录音处理在 [services](../../frontend/src/pages/recordings/services/)。这些组件和服务都不注册为页面。

1. 在 [pages.json](../../frontend/src/pages.json) 登记主包路径或分包的 `root` 与相对路径。分包目录保留在 `pages/<域>/`，避免把该包专用的控件和逻辑放进主包。跨包共用的组件和服务移到 `src/components/<域>/` 和 `src/services/<域>/`。
2. 在 [routers/pages.js](../../frontend/src/routers/pages.js) 增加命名路径。所有跳转走 [navigation.js](../../frontend/src/services/navigation.js)。宽屏详情从同一份路径表取值，分栏行为在 [layoutState.js](../../frontend/src/services/layoutState.js)。
3. 分别考虑 [主导航](../../frontend/src/services/axisNavigation.js)、[登录续接](../../frontend/src/services/authJourney.js)、[分享](sharing.md)、前进和返回。只有公开且可恢复的参数可用于分享和跨站切换。新路由补齐[页面巡检](visual-checks.md)的身份和可复现目标。
4. 页面请求经相应的业务服务发送。常用入口包括 [词条与录音](../../frontend/src/services/entryRecording.js)、[词典](../../frontend/src/services/lexicon.js)、[方言与圈子](../../frontend/src/services/guantou.js)、[整理](../../frontend/src/services/curationReview.js)和[本地工具](../../frontend/src/services/localTools.js)。请求身份、异常和静默模式见[身份与审计](auth.md)。

## 补词与纠错

[地方站兼容迁移 #424](https://github.com/e-dialect/xiangsheng-box/issues/424) 保留旧纠错回执。「我的记录 → 补词与纠错」的采纳仅表示编辑采纳反馈，公开词条须另行编辑发布。旧状态和来源文字原样保留，不自动转换成 [#731](https://github.com/e-dialect/xiangsheng-box/issues/731) 的结构化建议。

## UI 约定

先看[项目组件规范](../../frontend/AGENTS.md)和[样式参考](../../frontend/DESIGN.md)。页面壳提供导航、反馈和分享。录音、查词、设置及各类文章复用公共控件。按钮有明确的辅助名称，鼠标和键盘也能完成任务。首屏先回答当前页面的问题，详细证据在对应记录里查阅。

[词条页](../../frontend/src/pages/concepts/word.vue)的展开原文、相关概念和口音对比使用 [BaseButton](../../frontend/src/components/BaseButton.vue) 的 `variant="text"`，只有图标的操作使用 `toolbar` 并提供辅助名称。字号、间距和最小高度从[主题变量](../../frontend/src/styles/tokens.scss)读取。页面只负责安排位置，避免用深层选择器改变子组件的按钮。见[词条页样式审查](https://github.com/e-dialect/xiangsheng-box/pull/786#discussion_r4962401303)。

按[主题说明](themes/README.md)保持浅色、深色和跟随系统的一致性。首次访问跟随系统，日间为「素笺 · 朱砂」，夜间为「玄墨 · 绛砂」。已保存的明暗模式和个人配色继续生效。主导航用印线、字重和选中状态标示当前入口，键盘焦点另有描边。参见[四入口导航验收](https://github.com/e-dialect/xiangsheng-box/issues/217)。外观不会改变资料归属、审核资格和导航含义。新增或替换控件时，在 PR 中关联页面和问题，记录已测平台、尺寸及仍需真机确认的操作。

网络恢复后，即使没有打开主题中心，也会按新版完整目录补取已选且仍有权限的远程主题和局部装扮样式。游客重启时从同版本缓存恢复。参见 [#877](https://github.com/e-dialect/xiangsheng-box/pull/877) 和[重连回归](../../frontend/tests/unit/ThemeReconnect.test.js)。

手机底栏和宽屏侧栏使用同一套[主导航](../../frontend/src/services/axisNavigation.js)。点当前栏目可回根页面。在听、查、录三个栏目长按或按方向键 ↓ 打开快捷入口，由 [TDesign Popup](https://github.com/e-dialect/xiangsheng-box/pull/842) 承载。Tab 和 Shift+Tab 在选项之间循环，Esc 或点遮罩收起后，焦点回到原入口。访客可以先看贡献方式，真正录制、投稿和管理前仍核对登录与权限。录音草稿和进行中的测试保留在原任务中。见 [宽屏导航](https://github.com/e-dialect/xiangsheng-box/pull/827) 和 [快捷操作测试](../../frontend/tests/e2e/axis-shortcuts.spec.js)。

[乡音卡](../../frontend/src/components/EntryRecordingCard.vue)只在能逐字对齐时排逐字标记，整词标记留在词头旁。原始录音标音优先，来自词条的补充标记需有唯一、已审核的读音依据。音标自然换行，播放条有真实振幅才画波形。海报按钮沿用[公开录音查验](https://github.com/e-dialect/xiangsheng-box/pull/806)。列表省略空白说明，原有授权条件仍约束每次访问。

## 概念详情的读音试听

[词条详情](../../frontend/src/components/details/EntryDetailBody.vue)的读音和释义独立切换。上方按当前口音呈现词形与读音，下方按已整理的义项编号排列。只有明确限定的义项才显示读音入口。点开出处可分别看原文与用法差异，切换口音保留展开位置。读者可按站点能力带着当前义项进入纠错，修改后自行送审。参考[词条读音与证据](https://github.com/e-dialect/xiangsheng-box/issues/403)及[浏览器验收](../../frontend/tests/e2e/entry-sense-stage.spec.js)。

[统一检索与证据答案](https://github.com/e-dialect/xiangsheng-box/issues/672)保留原始问句，按服务端解释展示可取消的地区范围、近音候选和实证出处。听音入口只在对应语言/方言范围和服务端明确支持时显示。访客确认后才发送 0.1 至 5 秒短录音供本站比对，候选须自行试听核对。没有可靠结果时可转入投稿，搜索词仅预填到关联词条的查找框，发声人地区仍需确认。

在[查词](../../frontend/src/pages/search.vue)中，命中异写的结果保留主写、命中项及写法总数。点开该结果可直接查看对应词条。在[读音与释义](../../frontend/src/pages/concepts/word.vue)中，可从当前记录的异写提示进入同一详情。[异写对照](../../frontend/src/components/details/OrthographyClusterSheet.vue)只展示服务端收录的整词，三种以上等长写法与音节能逐位对齐时才补充逐字对照。选择「以此显示」只改变本页词头。收藏、分享、出处和实录仍指向原记录。详情的「依据」保留各书原写及分歧。

[写法类型筛选](https://github.com/e-dialect/xiangsheng-box/pull/846)默认保留旧版六种类型。只有本站本次 `GET /site-settings/capabilities` 返回的顶层 `supports_reviewed_writing_types` 为布尔值 `true`，才开放未定性写法、缺字记音、训读字和拟测本字。分享链接会等启动时的能力请求完成。若服务不支持该筛选，会提示移除该条件并保留其余查询条件。

主写用于展示。只有明确审定的写法才显示字源标签，拟测本字保留存疑标记和各自附注。单字「训」要求当前写法的 `semantic_loan` 已审定。缺字框 `□` 和实际的 `〇` 分别显示，保留异体选择符。各地点的异写合并要求同一词条或已确认的规范词条、同一方言点和相同读音证据。跨站对比没有公开编号时保留分行。见[读音与证据](https://github.com/e-dialect/xiangsheng-box/issues/403)、[归组测试](../../frontend/tests/unit/orthography.test.js)和[浏览器旅程](../../frontend/tests/e2e/orthography.spec.js)。

[五度跟读](../../frontend/src/components/lexicon/BreathingRubyBlock.vue)与词头按同一音节网格排版。点字看本音和词内实读，选择「学者全标」可保留显示偏好。拼音调号不能当作五度调值。只有已对齐的本调、实读资料才出曲线，缺少时间标注时按字均分并标示。浏览器跟读经用户启动后临时计算相对音高，离开时释放设备。每次跟读独立居中，缺少说话人音域标定与音节边界，曲线仅供观察，不据此判断高低或声调正误。正式投稿需另行录制并确认。小程序保留调值文字。参考[读音与录音](https://github.com/e-dialect/xiangsheng-box/issues/403)。

在[各地读音](../../frontend/src/components/lexicon/ReadingFamilyAtlas.vue)里切换口音时，词头和可用的五度曲线同步更新。地图只使用口音代表点。缺坐标时以示意图排列，避免误认成实际录音地点。巡音逐段匿名核对公开资格。切到「字族与星盘」可试听相关说法，切换中心继续查词。详见[读音与证据](https://github.com/e-dialect/xiangsheng-box/issues/403)和[概念地图验收](../../frontend/tests/e2e/concept-listening.spec.js)。

[口音比较](../../frontend/src/pages/phonology/accents.vue)仅对可匹配的读项计算占比。流向图的连线代表当前样本中的调类对应，选择后可查看例字，有两地公开录音时可交替听。样本比例不代表整地方言的相似程度。参考[音系检索](https://github.com/e-dialect/xiangsheng-box/issues/597)。

[概念详情](../../frontend/src/pages/concepts/details.vue)按词形与地区展示已记载的读音，主口音优先。按地区筛选后，巡音连播依次播放该列表中有公开录音的读音。点播放键只试听，点词头打开对应词条，补录沿现有入口带入词条和口音。分享链接里的地图位置仍可定位。见[概念详情浏览器测试](../../frontend/tests/e2e/concept-listening.spec.js)。

### 首选口音与本调推读

[读音组](../../frontend/src/utils/regionalReadings.js)优先使用同组的当地记录。没有目标口音的直接记录时，可按[分站公开规则](../../frontend/profiles/README.md#citation-previews)推读单字本调。由搜索结果打开详情时保留首选口音，明确指定读音的链接仍按原记录打开。详情分别展示推导依据、合成试听和原读。口音地图只标真实来源，推读不新增录音或词条。参见[候选层讨论](https://github.com/e-dialect/xiangsheng-box/issues/534)与[组件测试](../../frontend/tests/unit/ProjectedCitation.test.js)。

### 地区筛选与同音汇总

[通用筛选栏](../../frontend/src/components/DialectTreeFilterBar.vue)按目录中的 `qualified_code` 分段选择。只有一个分支时自动跳过，少量地点并排显示。地区站从本站范围开始，省略上级入口。旧点仍能用于精确定位，公开分片沿用目录配置。没有真实编号的中间层只用于浏览。界面筛选不能授予跨地区读写权限。

- 听音首页的「关注」和「推荐」共用听音范围。查词、概念对比和词条读音使用当前结果的真实点位。点位地图与读音选择相互联动，筛选本身不触发自动播放。
- 目录和主题集盒筛选当前已载入的公开试听样本。没有试听的概念在「全部」下保留。自定义集盒只按现有成员过滤，不改变收录顺序或播放资格。查音只在选定实际方言时请求资料。
- 快审按服务端授权范围和类型取数，地区选择仅收窄已返回的任务。补录题卡和同乡核音沿用个人主方言的精确范围。只有一个可用范围时直接显示，不提供无法执行的其他选项。

[紧凑行](../../frontend/src/components/lexicon/UniversalLexiconRow.vue)将转写、摘要和操作分开。概念对比在分页完整后，才将同一分支内写法、已核实音标、拼音与标注口径相同的读音折为可展开的汇总。推读、待核及分歧资料分别显示。折叠不改词条编号、来源、巡音顺序或各录音的播放授权。

[分页预取](../../frontend/src/composables/useSmoothList.js)只暂存当前页面的一次请求。查词与公开目录先显示首屏，再按需预取。用户翻页后才追加记录。换查询或失效的会话不能复用旧响应，读完筛选结果仍可取后续页。见[读音与证据](https://github.com/e-dialect/xiangsheng-box/issues/403)、[目录返回验收](../../frontend/tests/e2e/catalog-prefetch.spec.js)和[查词浏览器验收](../../frontend/tests/e2e/search-entry-hierarchy.spec.js)。

## 专栏中的有声词卡

在投稿正文末尾输入 `#` 和词面，从站内公开候选中选择词条。读者点 `#样词[entry:21]` 的词面可速览并打开词条，仅有公开可播候选的词条显示试听按钮。首屏按词条编号去重，每批最多 50 项，自动查询前 4 批，其余可打开速览核验。每次试听都会重新确认词条已审、实录公开且仍与该词条关联。保留原有逐字点选查词入口。

独立一行的 `#对比[entry:21, entry:22]` 可展开两至六个公开词条，`#概念:月亮` 打开概念查询。公开文章中，独立一行的规范哔哩哔哩 BV 视频网址可在 H5 上点击加载播放器，小程序可复制链接。其他文本按原文显示。渲染入口见[文章阅读器](../../frontend/src/components/details/ArticleReader.vue)，合成数据验收见[词卡浏览器测试](../../frontend/tests/e2e/article-word-cards.spec.js)。

## 乡音反馈分歧与补录

[手机分歧审核 #880](https://github.com/e-dialect/xiangsheng-box/pull/880) 按服务端的地区整理授权或 staff 地区管理授权以及工作台开关显示入口。仅有 staff 标记不能进入。默认核对本词，也可切换到全部词条。

地区整理员从「词条 → 查依据 → 查看整理记录 → 核对乡音反馈分歧」打开 `/pages/curation/signals`，可按主口音查看去重后的同音和异议人数，点开仍公开的录音。选择并存、按子片核对、待补真人录音或不采用后需确认。可从已处理页重开。若遇到反馈变化，请重新加载并再次核对，客户端不会自动重试裁决。

只有明确要求按子片核对或补录、且仍有至少五人参与和至少一人持异议的组，才在词条详情显示征音引导。公众看不到投票人、分片票数和录音地点。补录沿用现有投稿表单，仍需核实发声人方言点和授权。[移动端验证](../../frontend/tests/e2e/mobile-signal-review.spec.js) 使用合成数据。

## 同一页在不同屏幕上的行为

网页版在[共享详情](../../frontend/src/components/details/DetailAdminLink.vue)和整理工作台显示服务端授权的后台入口。详情只接受当前对象对应的相对路径，拼接运行时后端地址。换账号、打开分享链接或切换对象时不能复用上一份入口。小程序不包含后台跳转。分歧裁决和多表核对统一在 [Django 管理后台](admin.md#signals)完成。

- [整理工作台](../../frontend/src/pages/curation/index.vue)沿用 [#787 的后台入口](https://github.com/e-dialect/xiangsheng-box/pull/787)。首屏渲染后预取一页，距底 300 px 时追加。仅带版本和受保护媒体编号的录音草稿支持快审，点击通过或预设退回原因后有 3 秒可取消，提交后不可撤销。切后台或换账号会取消尚未发送的决定。其他审核员已处理同一版本时，工作台重新读取授权队列；网络失败则保留决定和依据供手动重试。网页版在主动试听后预热后两条音频，再次校验版本和访问权限才播放。小程序仅按需下载试听。[手机审核 #872](https://github.com/e-dialect/xiangsheng-box/pull/872) 的快捷细分仅沿用事务回执确认的同一媒体。复查不一致时清空播放器、刷新队列并要求重新试听。录音详情保留竞争解释时，整理员须为所选词条手填听辨依据。参见[合成验收用例](../../frontend/tests/e2e/curation-queue.spec.js)。
- 布局按当前可用宽度决定，自动分栏和用户选择双栏使用[同一个判定函数](../../frontend/src/services/layoutState.js)，手动单栏始终优先。宽屏保留主导航，列表和详情并列。折回窄屏后先读当前详情，返回时仍能看到原列表。网页版从工具入口打开副栏，独立地图和工作台沿用同一侧栏。已打开的自测、听音和合成工具保留原实例。小程序中无法内嵌的分包页仍按独立路由打开。
- [拼音方案](../../frontend/src/pages/phonology/filter.vue)优先使用已发布的本地点资料。上级共享资料的适用点移动后，由后端核对原限定码与当前点位，返回命中的 `reference_for`。前端不根据同名地点或上级分区扩大示范音范围。参见[地方拼音方案](https://github.com/e-dialect/xiangsheng-box/issues/700)。
- [查词](../../frontend/src/pages/search.vue)在未输入内容时按站点可用能力展示快捷入口，亲属称谓计算器可直接进入官方集盒。声韵调工具与高级筛选收到「专业音系」，见[音系检索](https://github.com/e-dialect/xiangsheng-box/issues/597)。播放按钮只管发音，卡片主体打开内容，释义可以用整行。用户可以留在结果列表旁看详情，切换读音不需要关掉整页。
- [集盒详情](../../frontend/src/components/details/CollectionDetailBody.vue)保留左侧检索结果。副栏较窄时目录列在正文上方，桌面空间足够时并排。官方主题和自定义内容各自保留编号及可见性。
- [概念列表](../../frontend/src/pages/concepts/index.vue)和[官方集盒卡片](../../frontend/src/components/collections/CollectionBoxCard.vue)随列表页批量接收可试听的代表读音。多地读音优先展示主口音，拼音与汉字对齐。试听前重新确认公开录音资格。播放和打开详情是各自的操作。见[列表试听浏览器测试](../../frontend/tests/e2e/regional-list-previews.spec.js)。
- [录语料](../../frontend/src/pages/recordings/README.md)将草稿箱与内容形式分开。进入新编辑页、切换账号和失去定位授权时要分别处理草稿、正在使用的设备和临时位置。游客在「本机草稿」可结束本次访问或确认清理已隔离的本地数据。参见 [#479](https://github.com/e-dialect/xiangsheng-box/issues/479) 与[共享设备回归](../../frontend/tests/e2e/draft-guest-handoff.spec.js)。
- 听页中已登录、配置主口音且关联正式公开词条的「我来录」可在 H5 原地打开录音面板。宽屏靠右，窄屏用底部半屏，切换时复用同一编辑器。编辑器沿用投稿页的录音、草稿与授权流程。采集中返回会提示先完成录音，提交通过后回到当前听页。其他入口沿用原来录音流程。见[听页补录浏览器测试](../../frontend/tests/e2e/listen-inline-record.spec.js)。
- [分享卡片](sharing.md)通过公开编号直达录音、选定的读音与词义或概念地图。预览和保存分别核对访客可见内容。见[跨站接收验收](https://github.com/e-dialect/xiangsheng-box/issues/704)。
- [账户](../../frontend/src/pages/users/me.vue)首页保留首选口音、消息、编辑资料、收藏、草稿和已授权的审核待办。展开「我的投稿与文件」查看贡献履历、文件和当前站点支持的投稿进度。进入「账户设置 → 外观设置」调整配色、明暗、字号、主题和拼音。在「隐私与授权」查看录音与统计说明，展开[游客足迹](../../frontend/src/pages/users/me/components/VisitHistory.vue)并解除关联，录音详情提供[其他用途回执](../../frontend/src/components/details/RecordingPurposes.vue)。见 [#678](https://github.com/e-dialect/xiangsheng-box/issues/678)。宽屏可从菜单查看贡献、收藏、个人集盒和本机草稿。私人副栏不写入分享地址。全局页眉不放常驻调色器。

相关改动沿用[录音阅读体验](https://github.com/e-dialect/xiangsheng-box/issues/404)和[中文缩放与可读性](https://github.com/e-dialect/xiangsheng-box/issues/705)的验收场景。

## 词条修订和文白读审核

[词条修订 #731](https://github.com/e-dialect/xiangsheng-box/issues/731) 的入口在词条底部「收藏与投稿 → 补充或纠正这个词条」。选择大意或主要写法、适用方言点，提交新内容、说明和依据。这里也显示本人对该词最近 50 条建议及处理结果。具体义项继续使用原来的纠错入口。

地区整理员从词条的「查依据 → 查看整理记录 → 审核词条与文白读建议」进入独立待办。采纳时服务端复核原文和时间戳，文白读还要核对原读音和主写法。原文有变时请核对后退回，说明将通过站内信送达。采纳主写法会保留原关联的历史，字源审定仍需单独核实。审核意见、投稿说明和依据不写进可见范围更广的整理历史。

从词条进入时先显示本词待办，可切换到全部词条。入口遵循本站的地区整理授权和工作台开关。词条历史包含仍关联本词且获准读取的文白读审核。遇到版本冲突，请刷新后再核对。仅在原会话、同条建议仍待处理时恢复本次审核说明。

独立页面位于 `/pages/curation/suggestions`。工作台总队列和「我的贡献」的整合等待 [#872](https://github.com/e-dialect/xiangsheng-box/pull/872)。移动端回归见 [端到端用例](../../frontend/tests/e2e/mobile-entry-suggestions.spec.js)。

## 贡献履历

直接打开[贡献履历](../../frontend/src/pages/users/contributions.vue)时，自动续期与履历请求可并行完成。同一账号的编号在本地存储和续期响应中可能采用不同的类型。比较编号的文本值，保留页面版本校验，换账号或离开后丢弃旧响应。浏览器回归见 [contribution-renewal](../../frontend/tests/e2e/contribution-renewal.spec.js)，涉及 [有声卡 PR 的履历检查](https://github.com/e-dialect/xiangsheng-box/pull/806)。

## 验证

在 `frontend` 运行 `yarn test:unit PageRoutes VisualRouteMatrix DocumentationLinks` 核对路径与页面文件。涉及主导航、分享或登录时再跑对应流程，构建与检查命令见[测试说明](testing.md)。

## 公开录音有声卡

H5 和配置公开网页基址的微信小程序可从「听」页公开录音卡或概念对比中可试听的真人读音旁一键打开海报预览，也可在录音详情生成。预览和保存分别匿名核对详情的公开状态和可播放资格。卡片为本机生成的 1080 × 1350 PNG，二维码直达该条录音的公开播放入口。产地铭牌只使用公开口音的地区路径。普通进入详情、外部链接和扫码落地均由用户自行决定是否生成、播放或保存。

微信地区构建使用 `VITE_H5_BASE_URL` 作为公开网页基址。当前构建接受 HTTPS 主机和路径。不配置时仍可使用既有微信原生链接分享。保存由用户明确点「保存图片」触发，受设备相册权限及应用隐私配置约束。拒绝后可保留预览并重试。
