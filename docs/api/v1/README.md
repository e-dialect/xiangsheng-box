# Entry / Recording API 说明

> 状态：当前公开契约。字段级定义见 [`openapi.yaml`](openapi.yaml)。

## 领域语义

- `Entry`：同一个词及其读音身份。无录音、写法尚不确定的词条也合法。
- `EntrySense`：同一 Entry 下的相关编号义；不同读音、词源或核心意义应拆为 Entry。
- `WritingForm`：汉字、俗写、借字、拟音、罗马字等可检索写法。
- `Concept`：WALK、RUN 等跨语言抽象概念，只用于关联发现。
- `PronunciationVariant`：某一 Entry 在特定地区的读音变化。
- `Recording`：音频、使用地区、录制者、类型和贡献者原始大意，不保存设备位置。
- `POST /visitor-sessions/` 签发站点内游客 ID 和凭证。读者选中带入足迹后，登录或注册成功时通过 `POST /visitor-sessions/claim/` 关联。凭证不得写入公开链接、产品统计或业务日志。查询与解除见 `/activity/me/`，细节见[游客足迹](../../platform/auth.md)。
- `POST /recordings/{recording_id}/purposes/` 按录音详情的 `purpose_receipt` 替换其他用途选择。未返回回执时不得推定许可。公开展示仍须通过原投稿与撤回入口处理。
- `GET /recordings/{recording_id}/` 仅向已登录的录音投稿人返回只读的 `publication_consent_version`。已记录的 `public-display-v1` 表示同意审核试听和审核通过后公开展示。旧记录无版本时返回 `null`。字段缺失时不推测是否授权。撤回后保留历史版本，以 `status` 和可见性判断投稿状态。
- `RecordingEntryLink`：录音与词条的多对多关系，角色为 `primary / mention / competing`。
- `EvidenceRecord`：贡献者原话或文献原文，不允许覆写。
- `UsageAttestation`：“我这里也这么说”的地区范围补证。

“行走的行”和“银行的行”是不同 Entry。“走＝步行”和“走＝奔跑”也可以拆成不同
Entry，再分别关联 WALK、RUN。接口可以返回多条记录。[读者页面](../../platform/reading.md)按写法、口音和读音归组，
不会因支持数、权重或 Concept 自动合并。

## 同一词条的多种写法

`GET /entries/` 及词条详情返回 `display_writings`。只列当前有效的整词，按原字面去重，首项与 `display_writing` 一致。查询第四种写法时，`matched_writing` 只回传实际命中的那一项。单纯匹配读音、释义或主写时它为 null。默认列表排除已跳转的副词条。

只有 `is_verified_type` 为真时才展示该词条上的公开考证说明。`proposed` 表示有出处的拟测，仍须标明存疑。`□` 表示缺字，`〇` 默认保留字面。公开书证摘要中的 `original_writing` 按每条依据返回，未注明原写时留空。旧客户端提交的 `writing_type` 不构成审定。

仅当 `GET /site-settings/capabilities` 的顶层字段 `supports_reviewed_writing_types` 为布尔值 `true` 时，客户端才可使用 `unclassified`、`missing_glyph`、`semantic_loan` 和 `proposed` 四个扩展筛选值。该字段由后端版本决定，缺省按旧版处理。

`writing_type` 筛选按词条和原写字面归组。同一组有相互冲突的有效审定时，该写法仅命中未定性（`unclassified` 或旧名 `uncertain`）。含 `□` 的写法始终按缺字处理。没有审定时仍兼容旧版拟音、罗马字检索。

`source_count` 合计独立书目和明确使用该写法的公开词录音，后者计入 `recording_count`。同书重印和同一录音的重复链接不另计。署名沿用资料的匿名显示设置。见[审校与来源](../../platform/backend.md#多写法与字源审校)。

## 统一检索与证据

### 文字问句与范围

直接提交原问句，例如 `GET /entries/?q=害怕用莆田话怎么说&mode=all`。已经在本地提取词头的客户端可传 `q=害怕&raw_q=害怕用莆田话怎么说`。两项各限 120 个字符。启用问句解析时按 `raw_q` 优先、`q` 次之、`search` 最后取值。综合和读音检索可使用此功能。字面、概念、例句、专门跨口音检索以及带 `ipa`、`romanization` 或 `status` 的筛选保留既有查询语义。

- 未指定地区时，问句中的地名可将结果收窄至本站可读范围内的对应分支。生效时 `search_meta.inferred_dialect` 返回编号和名称。遇到多个地点时，`dialect_candidates` 给出可选项，有共同父节点时可按该范围查找。
- 用户主动传入的 `dialect_id` 优先。分站客户端自动附加本站根节点时，可同时传 `implicit_station_root=1`。只有显式传入 `dialect_scope=subtree` 且所选地区集合恰好等于完整本站范围，才允许根据问句继续收窄。请勿给用户手选的筛选项添加此标记。
- 删除推断胶囊时保留原问句和用户主动选择的范围，重发并加 `infer_dialect=0`。例如 `GET /entries/?q=仙游话里外婆叫什么&infer_dialect=0`。

响应保持 `count / next / previous / results`。可选的 `search_meta` 返回意图、入口、查询核心词和当前页首条匹配类型。`fallback_used` 仅反映首条是否有扩展提示，逐条解释请看各行的 `match_info`。如 `reverse_sandhi` 表示按连读实音匹配，`homophone_approx` 表示汉字近音候选，`related_concept` 表示一跳相关概念。展示时保留这些提示，仍从词条本身读取写法、释义和读音。

`search_meta.answer_summary` 可并列返回本页最多四项有公开依据的说法。按 `entry_id` 打开原条目。书证数和实录数按卡片可展示的材料计，播放指定读音请使用对应 `readings[].recording_ids`。空列表表示本页无可展示的证据摘要，仍可查看候选。无可靠结果时可邀请读者提供线索，由读者确认后提交。

`GET /entries/suggestions/?q=langb` 返回最多八张公开词条卡。可传 `dialect_id` 和 `dialect_scope`。词头、异写、概念及公开别名、读音前缀可触发联想。使用 `match_info.label` 解释来源，读音命中时可同时显示 `plan_romanization`。

### 短音查字词

仅在 `/heritage/translate/` 明确带有 `lookup=1` 时适用。未传该参数的既有翻译流程独立运行。

1. 先发 `GET /heritage/translate/?lookup=1`。莆仙分站可不选点位，通用站需附加莆仙范围内的 `dialect_id`。此分支默认查子树，指定 `dialect_scope=exact` 可限定单点。仅当 `phone_search.lookup` 为布尔值 `true` 时显示录音按钮。
2. 按相同查询参数 POST，使用 `multipart/form-data` 的 `file` 上传一段 0.1 至 5 秒的声音。可附加 `preferred_dialect_id` 影响同音组内排序。访客每分钟限 6 次，按连接地址和可用的游客身份分别限制，登录账户每分钟限 12 次。并发占满也会返回 429。
3. 按 `candidates[].items` 展示并让用户试听确认。组内最多返回 48 项。`tone` 来自资料中的单音节方案调号，`transcribed` 固定为 false。补充单字资料可能没有关联词条，遇到 `entry_id=null` 时不要拼接详情链接。试听只使用候选的公开 `recording_ids`。
4. 输入无有效信号或无可靠候选时会收到 422。能力不可用或返回 503 时改用文字、拼音或近音查询，不把录音重发到翻译接口。

更详细的范围与证据边界见 [ADR-0009](../../adr/0009-low-compute-search.md)。

## 主要路径

- `GET /entries/` 支持综合、字面、概念、读音和例句检索。用 `mode=sound&q=buai&sound_scope=cross_accent` 可直接查跨口音匹配。省略 `sound_scope` 则优先展示本音。词头按 `plan_romanization` 显示，保留原书标音和 `ipa_context` 区分单读与连读。来源简写读 `book_sources`。
- `POST /recordings/`：最低提交音频、使用地区和大意；写法、音标可后补。
- `POST /recording-entry-links/`：提出主要词条、句中词或竞争解释。
- `POST /usage-attestations/`：提交地区使用补证。
- `GET /entries/bookmarks/` 与 `PUT|DELETE /entries/{id}/bookmark/`：私有收藏。
- `GET /curation/`、`GET /curation/tasks/`：按授权显示整理工作台。
- `GET /contributions/me/`：个人录音、补证、修订和地区足迹。
- `GET /curation/actions/` 与 `GET /curation/actions/{id}/`：登录后查看本人历史；有效整理员还可按角色、目标可见性和历史地区范围读取协作者记录。
- `POST /curation/actions/`：仅 staff 或有效整理员可提交；新动作保存 `authority_snapshot`，用于解释当时的角色、范围和有效期，不依赖可变的当前 grant。

## 手机审核的版本与依据

录音快捷细分与 `preserve_competing` 通过 `POST /curation/actions/` 提交 `changes.revision`，须与录音 `updated_at` 一致。版本缺失或过期返回 400（`changes.revision`），不写入关系或依据。快捷细分成功时，`recording_receipt` 给出事务内的录音 `id`、新 `revision` 和 `media_id`，历史查询不返回此回执。

竞争解释需指定 `changes.entry_id`，可指定 `changes.sense_id`。整理员在 `reason` 填写本次听辨依据，系统按整理员身份、录音版本及竞争关系独立留存，不作为公开投稿依据。可省略 `evidence_ids`。若提供，每条补充依据须对操作者可见，含直接支持本录音的 `supports` 关系，且 `source_metadata` 中的 `recording_revision`、`target_entry_id` 和可选的 `target_sense_id` 与本次判断一致。任一不符则整批拒绝。

## 地区修改与历史读取边界

Entry、Recording、PronunciationVariant 仅在 `draft` 且该目标没有语义动作历史时允许普通接口修改地区。
Entry 的义项、写法关联，以及 Recording 的录音关联已有整理状态或语义动作历史时，父对象也受保护；
关联历史版本不因 `is_current=false` 而被排除。PronunciationVariant 使用自身独立的地区范围。
其他状态或已有整理历史的目标需通过治理操作提供依据与理由；同值保存和非地区字段维护不受此规则阻止。
普通 API 无法把已审核对象的地区悄悄改掉并保留其审核状态；staff 也需使用治理路径。

地区整理员读取另一人的范围决策时，目标当前范围及快照中的前后范围都须处于其授权子树；
只有当前地方权限不能读取原上级范围的决策。词汇整理员按其词汇对象职责读取，录音关联还需录音可见。
无法判断历史范围或目标已删除时，对其他人的读取采取拒绝策略；本人仍能查到自己的历史。
协作者响应保留决策理由、前后快照与授权快照，actor 只保留 id，grant 管理备注不公开，证据 ID 按来源可见性过滤。
词汇整理员可读取目标录音及快照中竞争词条均当前可见的 `preserve_competing` 历史；这不授予其他录音审核或地区缩小历史的读取权限。
已到期/撤销的 sole-grant 操作者可读取自己的旧动作，但不能借此提交新动作或查他人的记录。

`authority_snapshot` 保存版本、采集时间、grant/staff 模式、角色、当时方言标识/路径、有效期及当时撤销状态。
不保存授权人的个人资料或管理备注；已有记录未回填，读取时显式显示 `unavailable`。
它受 CurationAction 的模型 save 和只追加 API 保护，不是对直接 ORM/数据库管理写入的防篡改保证。

## 方言范围

`Dialect` 是可以停在任一级的树。父节点只表示已知范围，不能推断所有子节点都使用。默认筛选为 `exact`。显式传 `dialect_scope=subtree` 才搜索所选节点及后代。页面显示自然名称与路径标签，服务端和资料工具使用稳定编号或限定码。[口音和行政地点](../../platform/dialects.md)分别记录。

## 历史数据

旧 Can/Nameplate/Flavor/Package 等表保留在数据库中作为只读归档，以便核对迁移来源。
它们没有公开 router、前端页面或自动选主执行路径。旧库导入器只创建 V2 对象，每个旧
词条先形成一个可追溯 Entry，每条旧录音只形成一个 Recording；含编号义和重复写法的
记录只生成待审核候选，不自动拆合。
