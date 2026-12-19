# 跟踪一条读音

[查词页](../../pages/search.vue)的单字预览和[词形页](../../pages/concepts/word.vue)都调用 [wordReadings](wordPresentation.js)。两处同时出错，先看这里收到的记录和返回的分组。仅预览出错，再查 [ReadingIndex](../../pages/search/components/ReadingIndex.vue) 的筛选与选中项。

## 卡片重复，或释义和声音串了

[sameReadingKey](../../utils/lexicalReadings.js) 根据写法、口音和可核实的读音证据判断哪些记录可以合并展示。检查文白层次、音标是单读还是连读、标音是否存疑。展示合并后，释义和出处仍要沿组内的 `rows` 回到原记录。

录音归属从 [groupEntryPhonetics](../../utils/entryPhoneticGrouper.js) 查起。核对原记录和读音的关联后，再看 [AccentRecordings](AccentRecordings.vue) 对[播放可用性](../../services/playbackAvailability.js)的判断。避免把同一张卡里的录音分给所有读法。

## 口音或字下标签有误

- [readingFamilies](../../utils/readingFamilies.js) 判断跨地点读音的关联，`readingNavigator` 决定当前方言下可切换的组。[resolveRegionalReading](../../utils/regionalReadings.js) 在组内按本地资料和可用规则逐级查找。推导结果保留来源，邻近地点的实录保留原口音。
- 文白标记先追[资料证据](../../utils/readingRegisterEvidence.js)，再查[逐字标记](../../utils/wordRegister.js)与[字头排版](ReadingHeadword.vue)。混读词中缺少证据的字留空，避免沿用相邻字的标记。

[平台读音规则](../../../../docs/platform/reading.md) · [地区适配待办](../../../../docs/stations/pxm/migration.md#pending)
