# 从页面跟到分包

遇到页面跳错，先在[路由表](../routers/pages.js)找页面名，再到[页面注册表](../pages.json)确认分包。分包的完整路径由 `root` 和包内的 `path` 拼成。[查词页](search.vue)旁边的 `search/components` 存放页内控件，网址仍然是 `/pages/search`。

## 点开查词结果后

- 想看各地怎么说，从 [openConcept](../services/lexicon.js) 跟到[概念详情](concepts/details.vue)。点某种写法时，跟着同一服务的 `openWrittenForm` 到[词形页](concepts/word.vue)。
- 想找某笔记录的释义和出处，从 [goEntryDetail](../services/navigation.js) 跟到[词条详情](entries/details.vue)。同一张卡可能关联多笔记录，遇到读音或例句错配，继续看[读音分组](../components/lexicon/README.md)。
- 从词条去补录，沿 `goRecord` 传入的词条编号检查[投稿页](recordings/README.md)。分包专用的编辑器和音频处理都在投稿页旁边。

## 进入集盒

官方集盒与自定义集盒复用同一详情页。从[集盒参数和取数路径](collections/README.md)区分主题编号、个人集盒编号和盒内目录项。

## 只有某种打开方式出错

宽屏点开后留在原页，先看 [openPage](../services/navigation.js) 是否让 [presentDetail](../services/layoutState.js) 接管详情。直接打开链接和从列表点入可能走不同路径。若只有主导航的选中态或返回位置异常，查 [axisForPage 和 switchAxis](../services/axisNavigation.js)。

分享后读音变了，核对[分享内容](../services/contentShare.js)携带的选中项和目标页读取的参数。网页还需核对[读音切换时更新地址](../services/readingSelectionLink.js)的逻辑。

[共享服务排错](../services/README.md) · [平台路由索引](../../../docs/platform/routes.md)
