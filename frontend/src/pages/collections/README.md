# 从集盒页面找到资料或个人内容

官方集盒和自定义集盒共用[目录页](index.vue)和[详情页](details.vue)。排查跳错集盒时先看传入的查询参数。官方主题和个人集盒分别分配编号，同一个数字可能指向不同内容。

| 要看的内容 | 入口参数 | 取数路径 |
| --- | --- | --- |
| 官方集盒 | 目录默认打开，详情传 `topic_id` 或支持的 `preset` | [主题架](../../components/collections/OfficialShelf.vue)通过[词典服务](../../services/lexicon.js)读取[主题目录](../../../../backend/guantou/lexicon/topics.py)。[主题视图](../../components/collections/CollectionBoxView.vue)根据方言和可用资料展示概念、比较或亲属计算 |
| 自定义集盒 | 目录用 `shelf=custom`，详情用 `id` | [集盒服务](../../services/collections.js)请求 `/collections/`。在 [CollectionViewSet](../../../../backend/guantou/guantou/restoration.py) 查公开列表、目录和收录关系 |
| 我的集盒 | 目录用 `mine=true`，登录后进入 | 同一套自定义集盒服务按作者查询。详情响应里的 `editable` 控制整理按钮，修改时后端再次核对作者 |

## 双栏阅读和返回

[详情正文](../../components/details/CollectionDetailBody.vue)与[集盒标题](../../components/collections/CollectionHeaderCard.vue)负责当前集盒。宽屏左边选目录，右边显示当前词，窄屏用[前后切换条](../../components/collections/CollectionReaderNav.vue)连续阅读。跳到词条再返回时，先核对目录里的真实编号，再复原选中项。官方集盒按公开概念编码逐页定位。定位期间可以主动改选，失败后从中断页重试，只有确认翻到末页仍找不到时才选第一项。官方集盒首屏按需读取录音覆盖情况，只统计对应概念的合格公开录音。不能据此推断某个读法有可播录音。

## 常见问题

- **亲属计算没有出现。** 从主题的 `presentation` 或 `preset` 查起。确认当前方言能加载[地方资料](../../../../docs/platform/local-tools.md)，再查详情页的 `mode`。不同品牌入口使用同一套展示逻辑。
- **对方怎么称呼我。** [计算器](../../components/localtools/KinshipCalculator.vue)沿已选人物反向计算，在正向结果下展示互称。起点性别未确定时分别核对各条件，保留能确认的分支。遇到本人、合称、缺少资料或无法唯一确定的人物时省略相应结果。分享仍只携带公开的正向概念，详见[互称用例](../../../tests/unit/KinshipCalculator.test.js)和[网页入口用例](../../../tests/e2e/kinship-reciprocal.spec.js)。
- **整理后跳到别的词。** 逐词阅读使用的 `section` 是当前集盒的目录项编号。添加时传词条或录音编号，移除和排序时传盒内关系编号。检查[逐词阅读用例](../../../tests/unit/CollectionWordReader.test.js)中的切换、返回和移除场景。
- **作者和访客看到的内容不同。** 先核对[站点范围](../../../../backend/guantou/siteconfig/README.md)，再查[词条和录音的可见性](../../../../backend/guantou/guantou/v2_views.py)。公开集盒不会让里面的私有资料变成公开资料。分享个人集盒时，[分享服务](../../services/contentShare.js)仅为公开集盒生成详情链接。

## 排查资料标签与权限

[集盒视图](../../../../backend/guantou/guantou/restoration.py)先检查集盒本身的公开设置和作者，再按实际访问者过滤词条、录音和关联。收纳候选使用 `for_collection=true`，添加时服务端重新检查。分站入口不会改变所有者。只拥有集盒不能读取他人后来隐藏的资料。

[发布状态](../../../../docs/platform/curation.md#publication)取自返回资料的 `publication_state`。录音关联上的状态指向要归入的词条。待审录音使用登录鉴权播放器，不能混入公开读音。排查时查[权限用例](../../../../backend/guantou/guantou/tests_collection_visibility.py)和[分享与切换账号用例](../../../tests/unit/CollectionWordReader.test.js)。

[页面导航](../README.md) · [集盒行为](../../../../docs/platform/product.md) · [已知待办](../../../../docs/TODO.md)
