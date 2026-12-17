# 同一份详情如何在两种布局中打开

从 URL 对应的页面开始。页面负责取参数、可见性、分享和触底。正文负责查资料、处理选中项、播放和清理。

| 路由文件 | 正文 | 切换时要保留的内容 |
| --- | --- | --- |
| [词条](../../pages/entries/details.vue) | [EntryDetailBody](EntryDetailBody.vue) | 读音、义项、录音分页和评论目标 |
| [录音](../../pages/recordings/details.vue) | [RecordingDetailBody](RecordingDetailBody.vue) | [相邻录音](RecordingTabs.vue)和当前录音自己的回复草稿 |
| [文章](../../pages/articles/details.vue) | [ArticleDetailBody](ArticleDetailBody.vue) | [阅读内容](ArticleReader.vue)和留言分页 |
| [集盒](../../pages/collections/details.vue) | [CollectionDetailBody](CollectionDetailBody.vue) | 当前集盒及目录中的选中项 |

## 排查方式

- 单独打开正常，右栏失效时，检查 [DetailHost](../layout/DetailHost.vue) 是否收到当前目标和可见性，再查[生命周期转发](detailLifecycle.js)。只有当前可见正文能继续翻页。迟到的请求不应切换正文或恢复上一段声音。
- 右栏切换内容时，[布局状态](../../services/layoutState.js)按页面实例保存选中项和返回位置。H5 可按需加载工具视图。小程序中共用正文有明确组件引用，其他分包工具通过独立页面进入。
- 分享卡片应从已加载、允许公开的对象生成。口音、选中义项和当前词形按[分享规则](../../../../docs/platform/sharing.md)处理。隐藏项、本人反馈、临时音频和还在编辑的文字不能带入分享地址。

浏览器回归见[双栏阅读](../../../tests/e2e/reading-workspace.spec.js)和[留言面板](../../../tests/e2e/discussion-sheet.spec.js)。
