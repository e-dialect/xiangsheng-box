# 本地异写候选报告

从 `backend/guantou` 运行管理命令。使用有权核对的本地资料，报告可能包含辞书原文和内部词条编号。

```bash
python manage.py mine_orthography_clusters \
  --sqlite /path/to/snapshot.sqlite3 --dialect-id 32 \
  --output /path/to/orthography_clusters_report.json

python manage.py mine_orthography_clusters \
  --input /path/to/observations.jsonl \
  --output /path/to/orthography_clusters_report.json
```

`--sqlite` 以 SQLite `mode=ro` 打开指定文件。也可用 `--database default` 读取由 `SQLITE_PATH='file:/path/to/snapshot.sqlite3?mode=ro'` 配置的本地快照。建议使用已冻结、包含词条和辞书表的完整副本。`--dialect-id` 可重复，数据库按指定的点编号精确筛选。文件模式如使用该选项，也须用整数方言点编号。报告文件须为新路径。运行命令不会迁移或修改数据库。

## 输入观察

UTF-8 JSONL 每行一条可回查的单义观察。一条语料在不同书目、义项或确切的读音语境下可重复给出。以下为合成示例。

```json
{"entry_id":"sample:17","dialect_id":"sample-point","writing":"刣","ipa":"tai55","ipa_context":"citation","gloss":"宰杀","source_work":"sample-book","citation":"第17页","original_writing":"刣","original_gloss":"宰杀。又作“杀”。","explicit_alternates":["杀"],"quote":"又作“杀”"}
```

- `entry_id`、`dialect_id` 支持正整数或稳定字符串。同一套输入请统一使用同一类型。`writing` 和 `original_writing` 须为出处实际记录的同一个完整写法。`source_work` 用稳定书目标识，重印版沿用原书标识。`citation` 记录可回查的页、条或录音位置。
- `ipa` 可使用连写或分音节的 IPA，并给出每个音节的实际调值。接受 `/…/` 和 `[…]` 记法，保留鼻化、声韵及各音节调值。`ipa_context` 支持 `original`、`citation`、`connected`，`reading_type` 可给出 `general`（默认）、`literary`、`colloquial` 或 `other`。只有语境和读音类型都一致的观察参与比较。
- `sense_id`、`reading_id`、`evidence_id`、`source_key` 可记录稳定的原资料标识。多义词请逐义项提供 `sense_id`。`concept_ids` 可记录已有的精确概念编号。若有原书确实标出的完整异写，可逐条抄入 `explicit_alternates` 和 `quote`，目前识别 `又作`、`亦作`、`也作`、`俗作`、`或作`、`又写作`、`亦写作` 后带引号或方括号的独立引句。
- 数据库模式自动读取带公开辞书出处的已整理词条、读音和义项证据。原样写法须与词条现行主写相符，并且释义与 IPA 各自有原书证据链接。旧站重录来源、对应义项有歧义及同点读音无法匹配的记录会被跳过。默认用数据库编号区分方言树节点，不推断宽泛节点的具体采录点。

义项与读音的绑定按快照自身结构读取。带有 `bound_pronunciation_id` 的义项仅比较实际绑定的读音。绑定在筛选区域之外时不改用其他读音。早期快照没有这一列时，按义项和读音各自的原书证据链接核对，不能据此推断绑定。命令只读所需字段。

《莆仙方言大词典·凡例》印刷第 1 页“用字”用“也作”提示其他写法，第 3 页第 6 款用“也说”等表示两地不同说法。只提取引号外独立成句的异写说明，保留完整引文。“也说”、地区说法、“义同”、否定句和引文内部的例句均不作为异写证据。即使各项候选条件成立，引文也不会产生已审关系。

## 报告与复核

- `source_quoted_groups` 单列一条原书引句中明确列出的同长度整词写法，保留词头与原文顺序。只有词头有对应的词条编号和读音观察，同一引句涉及多个地点也只计一次。引文中的其他写法不继承词头的读音、释义或编号。此表可能和下方候选共享同一引文，不能累加，也不能直接用于归并。带有否定、解释性尾句或长度不一的列举不进入此表。
- `clusters` 给出较强候选、各义项下的逐对依据和出处。候选成员须同点、同语境、同读音、等长，且共享逐条核对的完全相同释义。每一对还须有原书异写引句，或实际见于书目且至少有两个不同槽位框架的成对用例；同一框架的复印、重录、等音等义的不同书写及仅换调的重复用例只计一次。簇内每一对均须有自己的依据，两个局部证据不能通过多义词连成一个大簇。建议的主显示项优先使用 JSONL 明确提供的人工置顶 `reviewed_primary`，再考虑写法完整度、独立书目数和稳定字面顺序。数据库原词条的主写法不作为异写簇的人工置顶。
- `weak_pairs` 提供同读音且同精确概念或同释义的待查线索。概念关联及释义文字相同都只用于缩小核对范围。报告最多保存 1,000 对，并计入超过上限的处理次数。`exploratory_homophones` 是独立的同音待查观察，按写法数列出最多 50 桶，每桶最多 32 种写法的出处样本。它也会包含不同义项和明显同音异词。
- `curation_signals`（仅 SQLite 输入）保留单字表原记音、原地名和当前词条既有的已审其他写法。单字表只能辅助核看，原地名未自动对应数据库节点。每条成对出处的 `source_annotation_excerpts` 可提示原书原话，`gloss_contains_writing` 仅记录释义是否含有原写字面，均需结合引文和出处自行核对。报告以原码位保留 Unicode 异体选择符和 `〇`，只识别 `□` 为方形缺字符号，不生成未见于材料的整词组合。机器不填写字源审定结果。
- `skipped_buckets` 给出因规模超限而未比较的确切范围。`--max-bucket-size` 默认 64，支持 2 到 128。较强候选还受完全子图搜索预算约束，超限的整个桶不会截断成假候选。

报告的模式为 `orthography-candidates/v1`。核对完整释义、确切读音、原书上下文及真正的独立来源后，如需验证归并流程，应使用归并命令提供的只读预览另行生成审校清单，例如 `python manage.py apply_orthography_clusters --preview 1 2 --primary-id 1`。审校员针对本地合成数据库明确选择主词条、填写理由、核对证据和快照后，使用 `orthography-confirmations/v1` 的清单。外部 JSONL 的来源编号不能当成库内词条编号。
