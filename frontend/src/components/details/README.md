# 同一份详情如何在两种布局中打开

从 URL 对应的页面开始。页面负责取参数、可见性、分享和触底。正文负责查资料、处理选中项、播放和清理。

| 路由文件 | 正文 | 切换时要保留的内容 |
| --- | --- | --- |
| [词条](../../pages/entries/details.vue) | [EntryDetailBody](EntryDetailBody.vue) | 读音、义项、录音分页和评论目标 |
| [录音](../../pages/recordings/details.vue) | [RecordingDetailBody](RecordingDetailBody.vue) | [相邻录音](RecordingTabs.vue)和当前录音自己的回复草稿 |
| [文章](../../pages/articles/details.vue) | [ArticleDetailBody](ArticleDetailBody.vue) | [阅读内容](ArticleReader.vue)和留言分页 |
| [集盒](../../pages/collections/details.vue) | [CollectionDetailBody](CollectionDetailBody.vue) | 当前集盒及目录中的选中项 |

## 词形、读音和释义

- [EntryStickyStage](EntryStickyStage.vue)保留一个播放器，上滑后缩成词头。标签选择和分享都使用已核对的读音及义项编号。展开位置只保留公开编号，不复制摘录或资源地址。
- [EntrySenseList](EntrySenseList.vue)以同一条已整理义项为主干，多个来源在[出处抽屉](SenseEvidenceDrawer.vue)中逐项保留。分歧单列。不同编号的近义释义由编辑核对，界面不根据字面相似度改写资料。
- `bound_pronunciation_id` 为空时通用，旧接口缺少字段时保留原先的疑读提示。只有同条、可显示的显式绑定才能产生限定签。义项例句录音不自动配到某行文字上。
- 补充例句或来源走已有纠错队列，义项编号只作可编辑的审核线索。原始快照与读者建议分开，前端不能直接增改证据或改变署名。

## 排查方式

- 单独打开正常，右栏失效时，检查 [DetailHost](../layout/DetailHost.vue) 是否收到当前目标和可见性，再查[生命周期转发](detailLifecycle.js)。只有当前可见正文能继续翻页。迟到的请求不应切换正文或恢复上一段声音。
- 右栏切换内容时，[布局状态](../../services/layoutState.js)按页面实例保存选中项和返回位置。H5 可按需加载工具视图。小程序中共用正文有明确组件引用，其他分包工具通过独立页面进入。
- 分享卡片应从已加载、允许公开的对象生成。口音、选中义项和当前词形按[分享规则](../../../../docs/platform/sharing.md)处理。隐藏项、本人反馈、临时音频和还在编辑的文字不能带入分享地址。

浏览器回归见[双栏阅读](../../../tests/e2e/reading-workspace.spec.js)和[留言面板](../../../tests/e2e/discussion-sheet.spec.js)。
