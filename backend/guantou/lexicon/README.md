# 辞书查询与离线图谱候选

排查词条展示时，先分清写法、义项、读音、概念与来源记录。它们可以一起展示，各自在[核心模型](../guantou/models.py)和[辞书模型](models.py)中保留标识。调整合并展示前先看[查词与读音](../../../docs/platform/reading.md)。

## 用例正文与出处

词头代号和分隔符只在[导入解析](example_parsing.py)时解释。原文仍在底本与书证中。已入库的用例从 [ExampleText 和 SourceExample](models.py) 读取，旧版次可沿原有阅读器解析。例字、字例、例词、例句都可采用同一结构，无法可靠判断具体类型时保留为用例。字例只说明该字的用法，整词读音和录音仍须各有依据。

- 只有类别、词头、正文、译文、附注和词头位置都一致的内容才共用正文。一条出处由底本记录、原义号、在该义内的顺序定位，保留原片段与复核标记。不同口音的作者、音标、正文出处与录音关联各自保留。
- [阅读和检索](example_queries.py)先核对公开范围、当前写法和义项关系，按请求应用署名设置。单个正文不能授权读取其他出处。旧转录与原书还需有明确的对勘关系。保留每个底本编号，未对齐的旧义不自动挂到同名词或相同义号上。
- 词头位置按 Unicode 码点存储。接口的 `headword_ranges` 为 UTF-16 左闭右开区间，允许多次出现。`sources` 仅列可见依据，兼容字段 `source` 保留首个出处。展示层不需要按书名选择解析器。

新导入在同一事务内为支持的版次建索引。给旧版次补建时，先备份并在副本上执行迁移。用 `python manage.py index_source_examples --edition-id <版次编号>` 预演，可重复传入不同的版次。核对计划与复核量后，在相同命令追加 `--apply --expect <预演摘要>`。再次预演应无新增。已校对正文或出处有差异时整次中止，须先核对底本与义项。命令不会发布版次、覆盖人工用例或改变审核结果。

## 从页面查到数据

| 要查的现象 | 从这里跟进 |
| --- | --- |
| 某个词搜不到 | `/entries/` 先查[词条检索](../guantou/entry_search.py)。同形词聚合看 [written_forms.py](written_forms.py)，释义中可点的词看 [reader.py](reader.py) |
| 同一概念下缺少地方说法 | 从[概念扩展路由](urls/concepts.py)进入 [views.py](views.py)，检查[公开查询范围](queries.py)和[义项定位](anchors.py)。跨地区比较见 [comparison.py](comparison.py) |
| 来源署名或页码不对 | 从[来源解析](sources.py)核对版次和印刷页码，沿[署名策略](credits.py)和[释义展示](presentation.py)检查公开字段。后台保留原始出处与证据，公开侧遵循地区和来源设置，避免暴露扫描页索引、隐去的署名或私有媒体地址 |

完成分片迁移的站点按微片查找原乡镇点位。录音、读音和调查表继续使用原点位编号。地名目录先在全树核对历史别名的唯一性，再按本站范围筛选并返回现行路径。旧版分区仍存在时沿用原路径。缺失或歧义的点位需核对后再导入。

方言圈中的微片描述口音，行政地点记录采录位置。既有宽泛标签按有依据的[口音映射](../guantou/hinghwa_accents.py)解析，保留已有编号与归属。新增记录按实际提供的精度保存。当前分片和历史约束见[莆仙话资料](../../../docs/stations/pxm/migration.md#pending)。

空库可以直接启动。接入辞书前按[外部资料说明](../PUBLIC_MATERIALS.md)提供获授权的口音目录和拼音规则，预览地区点位后再导入。缺少音系依据时保留未知，认领旧资料署名需核对机构来源编号。

### 旧书的整词地域标注

兴化语记旧词的 `annotation`、简明词汇可选末列 `annotation` 和文读字汇的独立备注若明确写“仙游说法”，正文和对应书面音归仙游城关所属的鲤城微片。尚未迁片的目录沿用原城关节点。例句、地名、局部义项和兼及其他地方的说明不作为整词归属依据。真人发音保留原口音。

对已复用旧站词条的版次，可在 `backend/guantou` 运行 `python manage.py align_hinghwa_usage --edition-id <版次编号>` 核对计划。先保存可恢复的快照，再在同一命令后追加 `--apply --expect <预览摘要>`。只有台账、原始注记、标准音和证据链相互印证时才更正，冲突行列入 `review`。复跑检查 `changes` 为空。命令不改权限、原书、录音或审校状态。

## 官方集盒与概念地图

- [资料能力](capabilities.py)按 `dialect` 查询。省略参数或传 `all` 使用站点范围。`hasVoiceLookup` 反映听音查询的准备情况，需要确认模型能否运行时，用 `voice` 参数请求探测，再看 `hasVoiceModel`。操作权限仍由[站点和账户规则](../siteconfig/README.md)检查。
- [主题目录](topics.py)按 `roots` 和 `shelf` 参数返回主题层级与预览。`preview_labels` 优先列有录音的概念，`recorded_concept_count` 统计有确切义项对应、已审核且可公开播放的词或短语主录音所覆盖的概念。父主题对直接收录和子主题收录的概念取并集。主题详情也接受 `dialect` 过滤。
- [概念地图](atlas.py)指定 `concept` 并选择 `layer=dialect` 时，`points[].expressions[]` 将方言、写法、词条、义项、读音、拼音、音标、文白标记和录音放在同一条结果中。无法确定录音属于哪种读音时，`recording_id` 留空。同一读音有多个可播放片段时，查看 `recording_ids`。播放时按编号重新确认可访问性，避免按数组位置拼接。地图上的坐标代表已发布的行政地标。

## 候选导出

[导出命令](management/commands/export_hinghwa_graph_candidates.py)读取已发布的莆仙话辞书版次，输出逐行 JSON。只取指定版次中的公开词条及其概念证据。单字文白读资料留在辞书查询侧。

在 `backend/guantou` 运行前，替换示例中的版次和输出路径。选择仓库外的受控目录，避免将导出结果提交到代码库。

```sh
python manage.py export_hinghwa_graph_candidates --edition your-edition > /path/to/private/candidates.jsonl
```

可用 `--limit` 控制总量。可选的 `--legacy` 接受与旧词条版次校验和一致的只读快照。[候选生成器](candidates.py)只读取旧关系端点和公开状态，合并双向重复，跳过自环、不可见和已归入同一词条的关系。旧库没有链接时，关联情况仍待核实。

| 信号 | 用途 |
| --- | --- |
| `legacy_related_words` | 核实旧词条关联，只作为待判断的相关性线索 |
| `dictionary_sense_relation` | 核对辞书分义、相近说法、地区说法或互见，保留原方向与义项 |
| `exact_concept_links` | 用已明确指向同一概念的义项做对照 |
| `published_concept_relation` | 用已公开的概念关系和方向做对照 |
| `shared_topic` | 从共同主题寻找值得说明的联系 |
| `shared_writing` | 区分同形异义、不同来源和同一词的多个义项 |

导出在各类信号间轮转。按稳定的 `key` 对齐候选、版次和记录地址。最小候选包保留可用的公开写法、义号与概念标签，过滤疑似联系方式。原文、释义正文、源文件路径、账户、评论、投票与媒体留在原环境。需要看释义时按记录地址在获授权的本地库核对，证据不足时选 `insufficient_evidence`。

## 多个低成本模型的决策输入

`observed` 标记已有资料中的事实。只有含 `proposal` 的候选才提供概念关系决策所需的基本字段。模型在各自受信环境独立运行，按候选键汇总真实判定并补全关系说明、证据和独立评估。

[决策校验](decisions.py)默认使用 `dual_model`，按 `small` 和 `large` 登记模型。`cheap_consensus` 使用各自版本可核验的模型，`votes` 的键必须与 `models` 一致。每个模型都需给出 `accept` 和 `confidence`，判定一致且各自达标后才能进入关系。模型数量、置信度和评估条件以校验代码为准。

[决策命令](management/commands/hinghwa_graph_decisions.py)的 `ingest` 会写入批次，合格的新关系默认待审核。自动发布还需匹配公开证据、通过独立评估并显式启用 `--publish`。改动清单内容或发布方式时使用新批次名。确认批次归属和锁定状态后再执行 `withdraw`，它会撤回该批次下尚未锁定的关系。

[返回后端应用地图](../README.md)
