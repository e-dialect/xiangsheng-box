# ADR-0001 方言层级与读音模型

**历史决定，已由 [0006](0006-entry-sense-recording-domain.md) 和 [0007](0007-retire-legacy-can-nameplate-runtime.md) 取代。**

最初设计需要表达同一写法在不同地区、不同意义和文白层次上的差异。它将地区组织成树，允许多段录音支持一个读音。早期方案把读音绑定到旧的资料对象，无法独立收录没有录音的书面材料。

当前用 `Dialect` 表达已知范围，用 `PronunciationVariant` 记录地方读法，通过 `RecordingEntryLink` 将实录关联到指定记录。读者视角的归组规则见[查词与读音](../platform/reading.md)，口音与实际采录地分别见[方言与地点](../platform/dialects.md)。
