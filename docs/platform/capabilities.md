# 客户端能力与产品分析

## 能力开关

[客户端能力模块](../../frontend/src/services/capabilities.js)将编译能力与远程开关合并。听音、词条搜索、录音、补证和整理工作台的通用开关可由服务端关闭。小程序原生微信授权要求小程序构建。网页和 App 的微信跨端登录有独立的[部署开关](deployment.md#wechat-login)。

- `GET /site-settings/capabilities` 返回 `capabilities` 和当前范围的 `actions`。远程通用开关配置在 `SiteSettings.remote_capabilities`，已登记键缺省按启用处理。通用缓存期限与动作快照的时效由[客户端能力模块](../../frontend/src/services/capabilities.js)分别定义。
- 传 `dialect_id` 可查询当前范围内某地区的动作状态。服务端会综合全局设置、客户端及地区祖先规则，任何显式拒绝都生效。关闭文章或评论读取时，配套写入随之关闭。小程序文章和评论写入需要显式开放，客户端还要求新鲜的动作快照。
- 能力响应可用于界面提示和降级。写操作仍通过[服务端动作与范围检查](../../backend/guantou/siteconfig/stations.py)，再核对账号及资源权限。
- 小程序配置的后台模式为音频。H5 投稿的设备定位由浏览器在用户主动选择后请求，作为受限的录音私有位置处理。公开地区使用主动选择的行政位置或口音，产品事件排除设备坐标。

## 第一方事件

`POST /product-events/` 接收单个事件或批量事件。客户端将它作为静默遥测请求，关闭账号令牌和全站访客 ID。后端端点独立于访问审计。客户端和后端使用[事件字段白名单](../../backend/guantou/productanalytics/serializers.py)，服务端拒绝无效枚举或元数据。批量上限与按每日会话散列生效的限流见[接收端点](../../backend/guantou/productanalytics/views.py)。

| 用途 | 事件与计量 |
| --- | --- |
| 听音、查词 | `listen_feed_view` 按 Tab，`entry_search` 记录结果分桶和筛选数 |
| 投稿与整理 | `recording_submit`、`evidence_submit`、`curation_task_complete` 记录动作结果，按需要记录是否关联词条或任务类型 |
| 能力降级 | `capability_degraded` 记录能力名称与原因 |
| H5 分享 | `share_clipboard`、`share_system`、`share_opened` 按来源和结果计数。服务端根据已登记的请求来源归属站点，分享元数据保持为空 |

分析数据排除搜索原词、账号或内容 ID、昵称、联系方式、录音、审核理由和坐标。分享尝试、成功复制及页面打开分别计量，页面打开数不等同于独立接收人数。访问审计与主题事件使用各自的记录规则。

## 保留和验证

服务端以日期和密钥散列临时会话标识，按自然日统计事件数和会话数。原始会话 ID 不落库。每日去重数用于当日统计。原始 `ProductEvent` 的保留天数由 `PRODUCT_EVENT_RETENTION_DAYS` 控制，取值校验见[后端设置](../../backend/guantou/config/settings.py)。汇总 `ProductEventDailySummary` 保存日期、事件、平台、站点（分享）、来源、结果与计数，汇总按维度更新，可重复运行。

在后端目录运行 `python manage.py aggregate_product_events` 汇总历史日期并清理到期明细。容器启动和接收事件时也会尝试维护。部署有保留要求时应配置独立的每日任务，便于无流量时执行。用 `python manage.py test productanalytics siteconfig` 验证字段校验、保留清理和动作决策。

## 导出投稿旅程

在 Django 工程目录运行 `python manage.py export_journey_funnel --start YYYY-MM-DD --end YYYY-MM-DD`。两个日期都包含在内，按站点服务的时区划分自然日。默认打印 Markdown，供运营复盘。加 `--format json` 可供脚本复算，加 `--platform h5` 或 `--site <站点键>` 可缩小范围。只读命令保留原始事件与日汇总，不生成公开报表接口。

- [计算逻辑](../../backend/guantou/productanalytics/funnel.py)只在明细保留期内按自然日、平台、站点和临时会话去重。使用接收顺序判断先浏览、后提交。同一会话重复成功只计一次，不关联账号，也不把跨日、重启或换端的记录连成一个人。
- 录音提交的分母是收到成功或出错报告的日会话。一次会话可以同时有成功和出错，两者比例不能相加。报错可能出现在录音提交的任一步。同一会话后续成功可能对应另一条录音。
- 系统分享调起、复制成功和分享打开分别报告。现有站点维度只来自 H5 分享。按站点筛选时，未归属站点的浏览和投稿不会被分摊到地方站。
- 缺少样本或没有相应来源时显示空缺。有观测样本但没有达到下一步的会话可显示零。当天未结束、窗口内无事件的日期、当前缺少的业务指标另行提示。漏报、延迟及设备切换都可能影响观测比例。
- 活动、审核公开、实际播放和有效 Candidate 应由后续获准的独立证据核对。听音流展示无法证明已播放，成功提交也无法证明已公开。负责人需另核授权、事件覆盖与放量阈值。
