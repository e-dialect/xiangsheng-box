# 已知待办

这里记录代码里仍有限制、需要后续确认的地方。认领、优先级和进度请放在[对应工作包](contributing/work-packages.md)和项目看板。各模块的 README 负责说明从哪里开始改。

## 平台

- [ ] **统一文字补词与直接创建词条的发布策略。** [录入页](../frontend/src/pages/recordings/components/ContributionEditor.vue)提交补词建议后等待复核。[直接建词接口](../backend/guantou/guantou/v2_serializers.py)在省略公开选项时会因请求格式不同而改变可见性，还允许作者主动公开初稿。确定需要直接建词的角色、审核流程和存量初稿处理方式，验证普通账号不能绕过约定的发布流程。见[各入口的当前行为](platform/curation.md#publication)。
- [ ] **让方言圈的默认范围独立于品牌清单。** 当前[通用站选择上级圈](../frontend/src/const/branding.js)会参考分站登记的根。要让只有资料、没有独立分站的方言也能声明默认大圈。验证同一口音从主站、分站和分享链接打开时都尊重用户明确选择的范围。
- [ ] **让口音目录和题目按方言分别加载。** [前端题目](../frontend/src/utils/accentClues.js)按资料根匹配，[目录查询](../backend/guantou/lexicon/accents.py)仍依赖现有调查资料。增加新目录时需要隔离同名地点、题目和示例，确认切换方言后不会沿用上一组材料。
- [ ] **核对运营配置在页面中的实际作用。** 逐项对照[站点版本](../backend/guantou/siteconfig/README.md)、[前端服务](../frontend/src/services/README.md)和[首页](../frontend/src/pages/index.vue)。说明哪些内容由后台配置、哪些由页面固定。没有资料或被关闭的功能不应出现可点击的空入口。
- [ ] **按客户端补真人验收。** 参照[页面巡检](platform/visual-checks.md)检查微信分享回到当前对象、登录取消与继续、录音授权、折叠屏展开和键盘操作。在对应 PR 留结论和环境，避免把某次结果写成长期保证。

## 分站

[兴化语记待拆分清单](stations/pxm/migration.md#pending)分别说明测评与证书、奖励和账户、语音服务及地点资料的当前归属和跨区验收条件。变更前保留既有权限与编号。其他分站在自己的目录中登记差异，再从本页链接过去。

## 追加和关闭

沿用 `- [ ] **要解决的问题。** 当前限制、相关源码链接、怎么判断完成。` 的格式。已有 issue 就链接过去。合入后把稳定规则写回所属文档，移除已完成项，历史留在 PR 和 Git 记录中。
