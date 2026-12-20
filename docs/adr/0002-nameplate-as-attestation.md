# ADR-0002 铭牌与资料主张

**历史决定，已由 [0006](0006-entry-sense-recording-domain.md) 和 [0007](0007-retire-legacy-can-nameplate-runtime.md) 取代。**

旧方案将一段录音的写法、解释和来源登记为可查询的铭牌，允许多种主张并存，并保留修订前的材料。这要求每份主张先有录音，同一词有多条录音时会重复建档。

现有实现允许先建词条或先录音。`EvidenceRecord` 保存原始著录，`RecordingEntryLink` 表达主要词、句中词和竞争解释。`UsageAttestation` 只补证某地使用情况。新增页面与接口应遵循[当前模型](../platform/architecture.md)。
