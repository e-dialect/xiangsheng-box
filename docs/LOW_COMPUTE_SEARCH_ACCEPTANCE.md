# 统一检索验收记录

2026-12-26 · 关联 [#672](https://github.com/e-dialect/xiangsheng-box/issues/672)、[#437](https://github.com/e-dialect/xiangsheng-box/issues/437)、[#435](https://github.com/e-dialect/xiangsheng-box/issues/435)

**暂不放行。** 合成词库可验证路由、权限、兼容性与资源消耗。它不能确认真实语料命中率、真机录音质量或共享 4GB 主机容量。未用私人盲测集或用户录音，未连接公开站点数据库。文中所有自动造出的读音、词形和语义对应只用于软件回归。

起始基线为 `aef8b8fe`，随后在发布前对齐 `00734b91`，合并处理了投稿页登录上下文。执行指南的 SHA-256 为 `91c29750abf4f42da4aee6153f10584b33b7f2d99666ca92e7d62a8188a57036`。[决策记录](adr/0009-low-compute-search.md)与[接口说明](api/v1/README.md#统一检索与证据)列出调用方契约。

## 检索链与旧方案审计

在本机只读核对历史后端 [SEMANTIC_SEARCH.md](https://github.com/e-dialect/hinghwa-dict-backend/blob/7cdd1394f279a1f1ae9b6a12de0d7db297f59143/docs/SEMANTIC_SEARCH.md)。历史入口为 GET /words，词条变化在事务提交后登记版本，独立 worker 读取快照、用 BGE 编码、构建 FAISS 并原子切换 manifest。其成本包括模型和共享卷、任务租约与失败重试、增量失效追踪和定期校验。DeepSeek 原本就可关闭。旧方案未在本轮下载模型或重新跑分。未读取或复用 hinghwa-RAG 的实现、提示或数据。

| 可选路径 | 能力与代价 | 本次决定 |
| --- | --- | --- |
| 现有前端后缀规则加 SQL | 保留结构化过滤和原文命中。直接 API 调用不经过前端剥壳，“吃早饭”不能按连续子串命中“早饭” | 保留为兼容入口与降级路径 |
| 公开词项倒排加音节索引 | 新增本地预处理和失效负担。可解释字面、双字组、音近及一跳关系，无法推理未收录概念 | 本次选用，独立测量 |
| 离线预生成语义近邻 | 可离线补充口语改写。索引构建、审核和版本管理另有成本 | 仅消费现有公开且有排序的邻居，不启动外部服务 |

数据从公开词条、现行写法、已审义项与读音、公开概念和可核例句流向进程内索引。查询依次经过问句提取、显式范围与站点取交集、旧精确检索、分支内候选、条件复核、排序分页及证据展示。候选不写回。字形、来源和录音仍从原对象取回，只有明确绑定义项读音的可播放录音才挂到该读音。查不到时仅把线索放入投稿词条查找框，搜索地区需另行确认。

### 六项核验

1. 后端解析意图、引号、地名、读音与语义。显式选择优先，站点自动根例外须与站点范围完全相等。可取消问句推断。超长查询延续原接口的 400 响应。
2. 公开拼写和 IPA 检索保留旧顺序。莆仙限定码按完整路径选用 Profile。最多 8 音节、3 条切分、48 个二层候选、256 个粗筛候选。原实现去调时可把 di6 召回成开尾 di1，增加了逐音节检查与旧 SQL 防护。未把方志调号当作方案调号。
3. 汉字拟音优先尝试本地已核单字音。另附 4,500 字单字表，用 macOS ICU 的 Han-Latin 本地生成，字表选取与压缩格式见 [han_phonetic_bridge.py](../backend/guantou/guantou/search_profiles/han_phonetic_bridge.py)。固定宽度 40,500 字节，gzip 17,395 字节。无法消歧所有多音字，结果明确标为候选。旧字音补充依赖运营方提供的公开站点映射。
4. 语音使用显式 lookup 分支，不调用外部 ASR。验证游客限流、轮换标识、未选点的多锚点检索、57 个同音项、撤回、合音证据、过大上传与缺模型。未增加可选的基频先验，声调来自已记录的读音。
5. BM25F 使用四个字段组及指南权重，按单字与相邻双字组计分。多字查询要求至少一个双字组或两个不同单字，防止仅因“专”字把撤回的“专用例词”误召回。Entry 没有 REJECTED 状态，增强索引只使用公开 REVIEWED。SenseRelation 只采用具备公开证据的 SAME_MEANING，SemanticNeighbor 限公开前五并标“相关概念”。不把相关概念当成同义事实。
6. 联想覆盖现行写法、公开概念别名及多制式前缀，核验 langb 和 lorng。原来可见的公开草稿仍可按字面找到，语音增强不扩大草稿边界。

### 刷新及失效

直接用 SQLite 文件时间会因每次匿名审计写入而反复重建。COUNT 与 MAX(updated_at) 又会漏掉无时间戳关系表、批量更新与撤回。为此加入可逆迁移 0041，只写一行随机版本标记并在相关表安装 SQLite 触发器。未改语言模型字段。事务回滚同时回滚版本，事务内不共享文字索引。若表重建导致触发器缺失，退化为请求内索引。词项和音系结构按需分别重建，当前是版本失效后的整块重建，尚未实现逐词增量更新。单 worker 仅保留一个站点快照，多站点频繁轮转会付出冷启动成本。

已核验双份转录的展示资格还依赖 `LegacyImportRecord` 中的归档标记。整合来源过滤与普通检索时，附加可逆迁移 0044 监控该台账的增删改；只改归档标记也使版本失效，不假设只能离线切库。词条搜索先约束可见来源，再智能扩展和声韵调筛选，随后只合并同时命中的已核验两版，保留首次命中的排序位置，最后分页。只命中一版的来源筛选不替换为另一版。回退仍须先关闭依赖此台账失效的缓存路径，再撤销触发器。

匿名普通第一页才可短时复用，键隔离完整 URL、语言、站点及范围，登录请求和带实录或编辑者的卡片绕过。上限 64 项，每项压缩后最多 8 KiB，版本变化即不可复用。语音仅缓存公开词库音段和对象指针，返回前重新校验，上传音频不进入文本缓存。回退应先停用新代码，再在隔离副本验证反向迁移，勿删除业务数据。

## 多语言隔离和表示矩阵

| 场景和合成样本 | 类型与结果 | 缺口和下一步 |
| --- | --- | --- |
| 莆仙两地，a la、ang ma、ang na、ang nga，开尾与塞尾 | 词条和读音分开，片区推断、连读逆推、塞尾保护通过 | 文白与跨片真实读音仍需语言专家核验 |
| 闽南，故意共享 dy1、a1 da2、a1 ba2 | 莆仙 di、连读和阿巴拟音不跨界 | 多套罗马字转换需专属 Profile |
| 闽东，同样的反例 | 隔离通过 | 需独立音系材料 |
| 粤语，同样的反例 | 隔离通过，原样读音可由基础层处理 | 不推定粤拼与莆拼等价 |
| 吴语，同样的反例 | 隔离通过 | 发声态和连续地理变体需独立标注约定 |
| 客家，同样的反例 | 隔离通过 | 跨地区读法映射待本地核验 |
| 官话地方片，同样的反例 | 隔离通过 | 不能直接套用普通话近音投影 |
| 蒙古语，ᠠ、别写、早餐、早点 | 通用异写、问句、BM25F、一跳邻居及撤回通过 | 不代表已完成蒙古语分词或拼写标准 |
| 无成熟正字，只有地区、实录与口述大意 | Gap，现有录音对象可承载，语音词表仍要求主写法 | 需定无字形候选的展示契约 |
| 长篇田野录音含多说话人与多语言片段 | Needs ADR，短音入口不接收长录音 | 另核分段授权、说话人及片段与词条多对多关系 |

此矩阵区分软件隔离回归和仍待决定的核心表示问题，不据此关闭 #435。

## 可复现验证

仅使用新建测试库。下列命令在仓库根目录启动。真实语音另需已核验的模型、公开材料清单、ffmpeg 和原项目的推理环境。

```sh
cd backend/guantou
export SQLITE_PATH=:memory: SECRET_KEY=testonly JWT_KEY=testonly
.venv/bin/python manage.py check
.venv/bin/python -u manage.py test guantou.test_entry_search_modes guantou.tests_v2_evidence_search guantou.test_reading_scope guantou.tests_restoration guantou.tests_smart_search_triage heritage.tests localtools.tests guantou.test_smart_phonetics heritage.test_smart_voice heritage.benchmark_voice --noinput
.venv/bin/python manage.py shell -c "from guantou.search_profiles.bm25_index import benchmark_local_search; print(benchmark_local_search())"
cd ../../frontend
npx vitest run tests/unit/SearchPage.test.js tests/unit/SearchPreferredAccent.test.js tests/unit/SearchSoundLookup.test.js tests/unit/UserSearchService.test.js tests/unit/puxianBuc.test.js --maxWorkers=1 --minWorkers=1
# 使用本地开发服务的地址设置 E2E_BASE_URL
npx playwright test tests/e2e/smart-search.spec.js --workers=1 --reporter=list
```

H5 使用 Chrome 390×844 浅深主题。仓内旅程模拟 API，使用合成 WAV。另用临时 Playwright 夹具将搜索框实际发出的参数转发至本地 Django，其他页面依赖仍由夹具提供。10,000 条合成数据下，“害怕用莆田话怎么说？”返回 200 和甲乙并显示地区，“读起来像阿巴的是什么字”返回 200 和例词并显示近音候选。两条均通过。未用物理设备、真实账号或真人声音。

### 用例口径与运行结果

第 6 节按输入用例计数。仅 [分流及接口](../backend/guantou/guantou/tests_smart_search_triage.py) 就有 17 个问句、15 个拼写键及至少 12 个不同的词条查询。它们用 subTest 逐行断言，并非 44 个独立测试方法。另有 [音系](../backend/guantou/guantou/test_smart_phonetics.py) 和 [语音](../backend/guantou/heritage/test_smart_voice.py) 边界回归。

| 类别 | 核验的输入或边界 | 结果 |
| --- | --- | --- |
| 问句 | 害怕用莆田话怎么说、仙游话里外婆叫什么、哪里把父亲叫郎罢、显式选择及取消推断 | 通过 |
| 描述 | 很害怕、吃早饭、吃早飯、锅底焦了粘住、一跳后撤回 | 通过 |
| 汉字拟音 | 阿巴、老资、郎爸、阿sau、已有字面结果 | 通过 |
| 多制式 | lorngba、lorng2 ba5、a̤u、chah、aⁿ、ɬi⁵³³、tsʰi、tshai、zhang、shi、jiao、qiu、xi、fu、san | 通过 |
| 声母类化 | a la、ang ma、ang na、ang nga 和禁止逆推的 ah la、ah6la1、aʔla | 通过 |
| 塞尾与混合约束 | di6、dih、diʔ、di7、骂人话与 diao 的交集 | 通过 |
| 短语音 | 跨点、同音、撤回、无模型、访客、超限、浅深主题候选跳转 | 合成与模拟通过，真实推理未验 |
| 语言隔离 | 七个对照分支复用相同拼写，见上表 | 合成矩阵通过 |

系统检查、迁移一致性检查、改动文件 Black、前端 lint 及接口契约检查通过。Redocly 仍警告已有的 from-hinghwa 与 bookmark 路径存在歧义。对齐新基线前，前端全量运行 221 个文件、2,246 项通过、4 项跳过，H5 与微信小程序检查构建通过。既有搜索旅程 9 项通过。对齐后复测指定五组，加 AudioCapture、RecordingQuickFollow、RecordingCreateDraftReuse，共 205 项通过。各批次含重叠用例，不累计。

### 时延和内存的判读方式

本机为 10 核 Intel Mac。运行期间其他工作负载很高，系统一分钟负载超过 400。以下记录墙钟时间，不按核数或负载修正。基准使用独立 Django 测试进程，SQLite 测试库，单线程串行请求。HTTP 数据由 Django 测试客户端经过路由和视图取得，不含网络和浏览器绘制。P95 取升序第 95 项。

- [文本脚本](../backend/guantou/guantou/benchmark_search.py) 在 10,000 条合成记录上测量。core 仅含分流和索引召回。entries 先预热一个词，循环 10 个查询各 10 次。suggestions 循环四个前缀各 25 次。repeat 紧接着再跑同一组。h5_params 改用页面发出的字段和分页参数。重复输入可能命中匿名缓存。counts 为各输入第一轮结果数，不能解释为准确率。
- RSS 以造数后垃圾回收为基线，记录文字加音系、加入语音投影、完成 HTTP 后三个时点。内存库和 Python 分配器可能复用已申请空间。HTTP 后的差值还包含视图和序列化相关内存。此方法未模拟 Gunicorn 多进程、模型或真实站点分布。曾在独立进程读取磁盘夹具测得优化前增量 19,734,528 字节，改为连续数组及排序键后文字与音系合计 11,468,800 字节。该早期夹具未填全 IPA，不用于最后判定。
- [语音脚本](../backend/guantou/heritage/benchmark_voice.py) 向本地 lookup 接口提交 0.4 秒合成 WAV。每组另记首次请求，再统计 100 次。模拟解码和推理，实际执行投影、排序与结果查询。无模型组验证 503。tracemalloc 只测投影中的 Python 分配，与 RSS 不能相加。仅在提供获准使用的本机模型及运行时时，才可用 VOICE_BENCH_REAL=1 复测同一脚本。真实语音精度还需另备授权评测材料。

### 结果与放行条件

| 测项 | 中位数 ms | P95 ms | 判定 |
| --- | ---: | ---: | --- |
| 文字索引运算 | 0.163 | 7.536 | 仅核心部分低于 25 ms |
| GET /entries/ | 7.778 | 504.841 | 超过 25 ms |
| GET /entries/ 重复 | 5.702 | 42.818 | 超过 25 ms |
| GET /entries/ 使用 H5 参数 | 8.992 | 699.317 | 超过 25 ms |
| 联想 | 5.798 | 71.788 | 超过 10 ms |
| 联想重复 | 7.311 | 29.222 | 超过 10 ms |
| 首轮模拟解码和推理的短音请求 | 484.86 | 894.19 | 单是此路径已超过 350 ms |
| 首轮无模型拒绝 | 24.77 | 181.73 | 全部 503，仅验证降级 |
| 语音修订标记更新后，模拟推理 | 296.40 | 502.88 | 超过 350 ms |
| 语音修订标记更新后，无模型 | 24.71 | 116.32 | 全部 503，仅验证降级 |

此轮文字与音系 RSS 增量 6,897,664 字节，含 10,000 组语音投影 9,502,720 字节，HTTP 后 13,557,760 字节，三个时点均低于 16 MB。冷建两段共 2,390.42 ms。前一轮 10 秒缓存、不完整 IPA 夹具的 entries P95 为 737.609 ms。版本校验、压缩索引和有界缓存降低了重复查询开销，但仍需在负载受控的机器对首查按旧 SQL、候选复核和卡片序列化分段采样。不能把两轮差异全归于优化，也不能以缓存命中或单纯索引运算替代真实接口指标。

放行前需完成对有变动词项的局部更新和多进程失效验证，在受控设备用获准数据复核延迟与内存，补跑真实 ONNX 解码及真机查音。保持公开范围和证据复核，不用删减返回字段或只测试热缓存来达标。

来源过滤、分页及失效联调属于正确性复核，不能替代 [#895](https://github.com/e-dialect/xiangsheng-box/issues/895) 中的资源门槛或真实授权盲测（当前报告 0/600）；三项门槛分别为接口 P95 25 ms、冷建 120 ms、RSS 增量 16 MB。若维持当前门槛，则未通过的版本仍不得据此放行。是否延期目标范围由维护者另行决定并记录；此联调不改变任何数值标准或真实站点回退条件。

## 命令输出

下列日志仅省略运行器本机路径及终端色彩提示。草稿导入信息来自原有 localtools 测试的临时库。

### Django 系统检查、回归与短音

```text
System check identified no issues (0 silenced).
Found 85 test(s).
Creating test database for alias 'default'...
System check identified no issues (0 silenced).
......................................................已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
.已导入草稿 闽.莆仙 · 聪明花开 · putian-reading-practice-1
.已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
闽.莆仙 · 拼音方案 · putian-city-reference-3 已存在
已导入草稿 闽.莆仙 · 聪明花开 · putian-reading-practice-1
闽.莆仙 · 聪明花开 · putian-reading-practice-1 已存在
已导入草稿 闽.莆仙 · 亲戚计算器 · putian-kinship-basic-1
闽.莆仙 · 亲戚计算器 · putian-kinship-basic-1 已存在
.已导入草稿 闽.莆仙 · 聪明花开 · putian-reading-practice-1
.已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
..已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
.已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
.已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
.已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
.已导入草稿 闽.莆仙 · 拼音方案 · putian-city-reference-3
.已导入草稿 闽.莆仙 · 聪明花开 · putian-reading-practice-1
..........Synthetic projection: rows=10000 groups=9971 traced_retained=2516167 peak=3390855
mock inference: statuses={200: 100} first_ms=646.28 p50_ms=484.86 p95_ms=894.19
no model: statuses={503: 100} first_ms=109.13 p50_ms=24.77 p95_ms=181.73
..........
----------------------------------------------------------------------
Ran 85 tests in 237.318s

OK
Destroying test database for alias 'default'...
```

### 前端指定五组

```text
RUN  v2.1.9 ./frontend

 ✓ tests/unit/SearchPage.test.js (91 tests) 1264ms
   ✓ search controls and reading cards > opens the requested meaning immediately and groups alternatives before pages of mentions 313ms
 ✓ tests/unit/SearchPreferredAccent.test.js (6 tests) 799ms
   ✓ search preferred hometown accent bar and inferred badge hint > hides PreferredAccentBar when accent capability is disabled and avoids forbidden selectors 328ms
 ✓ tests/unit/SearchSoundLookup.test.js (7 tests) 78ms
 ✓ tests/unit/puxianBuc.test.js (19 tests) 16ms
 ✓ tests/unit/UserSearchService.test.js (2 tests) 110ms

 Test Files  5 passed (5)
      Tests  125 passed (125)
   Start at  14:55:54
   Duration  35.93s (transform 7.80s, setup 1.44s, collect 12.05s, tests 2.27s, environment 12.76s, prepare 1.29s)
```

### 对齐基线后的八组

```text
RUN  v2.1.9 ./frontend

 ✓ tests/unit/SearchPage.test.js (91 tests) 5941ms
   ✓ search controls and reading cards > opens the requested meaning immediately and groups alternatives before pages of mentions 1067ms
   ✓ search controls and reading cards > keeps the shelf, dialect scope, search modes and advanced filters available 928ms
   ✓ search controls and reading cards > retains the variant under the chosen prefix without matching an identically prefixed sibling 345ms
   ✓ search controls and reading cards > keeps same-writing hits without indexed senses individually accessible 416ms
 ✓ tests/unit/AudioCapture.test.js (39 tests) 4300ms
   ✓ AudioCapture > shows untimed uploads without a zero duration and keeps late metadata while playing 608ms
   ✓ AudioCapture > waits for native stop before accepting a fresh recording and ignores duplicate stop 405ms
 ✓ tests/unit/RecordingQuickFollow.test.js (12 tests) 3080ms
   ✓ quick synonym follow-record mode in create.vue > activates quickFollowMode on quick=1, autofills gloss, completes gloss step and folds non-essential fields 644ms
   ✓ quick synonym follow-record mode in create.vue > uses a general sense but requires input when only a headword exists 336ms
   ✓ quick synonym follow-record mode in create.vue > resumes the chosen reading but requires each speaker to confirm their own region 430ms
   ✓ quick synonym follow-record mode in create.vue > preserves existing draft gloss and expands full form on toggle or missing gloss validation 526ms
   ✓ quick synonym follow-record mode in create.vue > preserves quick=1 across guest deep-link interception and mid-session auth expiry capture 304ms
   ✓ reading quick-follow triggers on EntryDetailBody and word.vue > triggers quick=1 with only the target entry and pronunciation on EntryDetailBody for guests and members 310ms
 ✓ tests/unit/RecordingCreateDraftReuse.test.js (29 tests) 420ms
 ✓ tests/unit/SearchPreferredAccent.test.js (6 tests) 2075ms
   ✓ search preferred hometown accent bar and inferred badge hint > hides PreferredAccentBar when accent capability is disabled and avoids forbidden selectors 931ms
   ✓ search preferred hometown accent bar and inferred badge hint > switches guest and account preferred accents locally without changing search scope or re-querying /entries/ 456ms
 ✓ tests/unit/SearchSoundLookup.test.js (7 tests) 330ms
 ✓ tests/unit/puxianBuc.test.js (19 tests) 13ms
 ✓ tests/unit/UserSearchService.test.js (2 tests) 9ms

 Test Files  8 passed (8)
      Tests  205 passed (205)
   Start at  15:02:22
   Duration  125.12s (transform 20.51s, setup 5.24s, collect 38.79s, tests 16.17s, environment 42.21s, prepare 3.51s)
```

### H5 搜索与短音旅程

```text
Running 5 tests using 1 worker

  ✓  1 tests/e2e/smart-search.spec.js:5:3 › smart search keeps source evidence and cancels inferred scopes in light (34.5s)
  ✓  2 tests/e2e/smart-search.spec.js:49:3 › guest confirms an ephemeral audio lookup and opens a candidate in light (5.9s)
  ✓  3 tests/e2e/smart-search.spec.js:5:3 › smart search keeps source evidence and cancels inferred scopes in dark (6.7s)
  ✓  4 tests/e2e/smart-search.spec.js:49:3 › guest confirms an ephemeral audio lookup and opens a candidate in dark (6.9s)
  ✓  5 tests/e2e/smart-search.spec.js:81:1 › a model outage leaves the text and approximate spelling route available (6.3s)

  5 passed (1.4m)
```

### 混合查询与内存

```text
15:02  2 users, load averages: 442.42 344.44 270.76
139 objects imported automatically (use -v 2 for details).

System check identified no issues (0 silenced).
{'phone_groups': 10000, 'combined_rss_delta_bytes': 9502720, 'rows': 10000, 'terms': 40125, 'router_bm25_build_ms': 2016.12, 'sounds_build_ms': 374.3, 'rss_delta_bytes': 6897664, 'core': {'n': 100, 'p50_ms': 0.163, 'p95_ms': 7.536, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}}
----------------------------------------------------------------------
Ran 1 test in 47.407s

OK
{'phone_groups': 10000, 'combined_rss_delta_bytes': 9502720, 'rows': 10000, 'terms': 40125, 'router_bm25_build_ms': 2016.12, 'sounds_build_ms': 374.3, 'rss_delta_bytes': 6897664, 'core': {'n': 100, 'p50_ms': 0.163, 'p95_ms': 7.536, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'entries': {'n': 100, 'p50_ms': 7.778, 'p95_ms': 504.841, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'suggestions': {'n': 100, 'p50_ms': 5.798, 'p95_ms': 71.788, 'counts': [1, 8, 8, 1]}, 'entries_repeat': {'n': 100, 'p50_ms': 5.702, 'p95_ms': 42.818, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'suggestions_repeat': {'n': 100, 'p50_ms': 7.311, 'p95_ms': 29.222, 'counts': [1, 8, 8, 1]}, 'h5_params': {'n': 100, 'p50_ms': 8.992, 'p95_ms': 699.317, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'after_http_rss_delta_bytes': 13557760, 'reused': True}
15:07  2 users, load averages: 442.07 434.89 338.97
```

### 语音缓存失效补测

首轮语音投影按十秒窗口核对行数和最近更新时间，会漏掉不更新时间戳的批量改音。补丁让语音共用 0041 修订标记，没有有效标记时禁止复用。新增 POST 回归核对批量更正 IPA、暂时下架再重新公开，以及相同修订下的缓存命中。补丁只涉及语音，未重跑全量前端或原有 85 项。下列 11 项包含 10 项回归与一次语音基准。首轮使用内存测试库，补测使用同样已迁移的空白合成测试库磁盘副本，机器负载也有变化，不以两次耗时差推算优化比例。可用上文命令中的 heritage.test_smart_voice 和 heritage.benchmark_voice 两个模块复测。

```text
...........
----------------------------------------------------------------------
Ran 11 tests in 66.250s

OK
139 objects imported automatically (use -v 2 for details).

Synthetic projection: rows=10000 groups=9971 traced_retained=2515577 peak=3388180
mock inference: statuses={200: 100} first_ms=333.68 p50_ms=296.40 p95_ms=502.88
no model: statuses={503: 100} first_ms=117.99 p50_ms=24.71 p95_ms=116.32
```

## 首查开销排查与第二次优化

原实现和报告对齐到 `70b5afe1` 后，三项补丁经 git range-diff 核对内容未变。以 `d7b374bf` 为对照，使用同一份独立合成库的两个副本，分别启动 Django 测试客户端。先预建文字与音系索引，然后按上文 H5 参数遍历查询，接着测联想。用 connection.execute_wrapper 统计每个请求的 SQL 次数，按 process_time 计进程 CPU 时间。诊断库为早期 10,000 条夹具，不用它推断含完整 IPA 的常驻内存。

逐张卡片解析文白读标注时，每个有读音的词条都要另查证据和主写法。改为在词条列表和联想的当前页收集已按站点过滤的读音，复用原有的批量证据核验方法，按读音 ID 分发标注。空列表和单条详情仍保持各自契约。另在旧例句检索中排除空 JSON 数组，SQLite 没有候选证据时省去构造五条空的证据子查询。

| 首次请求 | SQL 次数，前 → 后 | 进程 CPU ms，前 → 后 | 墙钟 ms，前 → 后 | 返回字节，前后相同 |
| --- | --- | --- | --- | ---: |
| a la，16 条 | 59 → 29 | 357.8 → 349.0 | 1622.9 → 3933.7 | 23998 |
| langb，8 条联想 | 36 → 22 | 138.8 → 113.5 | 786.9 → 824.3 | 12025 |
| lorng，8 条联想 | 36 → 22 | 135.3 → 115.2 | 651.0 → 648.5 | 11963 |

每行仅一次诊断，SQL 次数下降，墙钟时间没有一致改善。回归另将批量和原有逐项输出按完整 JSON 对比，并验证两个读音中仅有证据的读音显示文白标注且遵守匿名来源设置。

定向运行搜索模式、证据检索、读音范围、旧入口、SmartSearchTests、文白读和例句共 70 项通过，耗时 309.307 秒。加上匿名来源断言后，单独复测 test_variant_form_and_atlas_serialize_the_same_anonymous_reading 通过，耗时 12.353 秒。测试用本机合成库副本，已有 SimpleUI 发出两条 Django 弃用警告。

### 整词边界与测试隔离

[首次分支 CI](https://github.com/e-dialect/xiangsheng-box/actions/runs/51914370782/job/160506727925) 共跑 920 项，有 1 处断言失败、1 处错误及 2 项跳过。文白读批处理后仍需另外修复以下两项。

- 异写不能逐字拼合。旧 BM25 的字频会把来自台鱼和杀𩵼的两个字合计为同一词条命中。现用带边界的 UTF-8 字节数组和每个词条的偏移表复核，只有同一个已收写法中的连续片段才能给多字查询计词形分。释义、概念和例句仍可独立贡献语义分。保留原有五种整词异写断言，另验证跨三字写法拼接、实际连续片段和独立释义。
- 事务用例改为在临时库内按父级依次建立闽、莆仙和莆田节点。连续运行两次，覆盖上一个用例已清空迁移种子数据的场景。与原异写回归、SmartSearchTests 一起共 11 项通过，耗时 29.653 秒。

### 追加原始输出

第一次追加运行使用上文原始基准命令，含批量文白核验，尚未增加词形边界数组。第二次追加在同样的内存 SQLite 上复用已迁移的空测试库副本，直接调用相同的 seed、benchmark 和 Django Client，含词形边界数组。两轮均保留真实查询和计时，未从结果中剔除慢请求。

最新一次的 100 次混合运算 P95 为 22.964 ms，GET /entries/ 为 333.556 ms，H5 请求为 235.635 ms，联想为 70.578 ms。重复查询分别为 9.688 和 11.579 ms。两轮都没有通过全部接口时延门槛。第二次含语音投影的索引 RSS 增量为 11,128,832 字节，HTTP 后进程增量为 30,732,288 字节，已超过 16 MB。后者包括测试客户端首次加载的依赖及整个请求链，不能全部归因于索引。尚缺同样预热条件下旧版与新版的独立 worker 对照，不能宣布真实服务内存达标。

```text
15:20  2 users, load averages: 468.77 390.75 364.46
139 objects imported automatically (use -v 2 for details).

System check identified no issues (0 silenced).
{'phone_groups': 10000, 'combined_rss_delta_bytes': 9064448, 'rows': 10000, 'terms': 40125, 'router_bm25_build_ms': 10332.22, 'sounds_build_ms': 1774.13, 'rss_delta_bytes': 6197248, 'core': {'n': 100, 'p50_ms': 0.237, 'p95_ms': 55.516, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}}
----------------------------------------------------------------------
Ran 1 test in 83.917s

OK
{'phone_groups': 10000, 'combined_rss_delta_bytes': 9064448, 'rows': 10000, 'terms': 40125, 'router_bm25_build_ms': 10332.22, 'sounds_build_ms': 1774.13, 'rss_delta_bytes': 6197248, 'core': {'n': 100, 'p50_ms': 0.237, 'p95_ms': 55.516, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'entries': {'n': 100, 'p50_ms': 6.086, 'p95_ms': 980.631, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'suggestions': {'n': 100, 'p50_ms': 7.746, 'p95_ms': 154.735, 'counts': [1, 8, 8, 1]}, 'entries_repeat': {'n': 100, 'p50_ms': 6.803, 'p95_ms': 75.248, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'suggestions_repeat': {'n': 100, 'p50_ms': 7.158, 'p95_ms': 146.024, 'counts': [1, 8, 8, 1]}, 'h5_params': {'n': 100, 'p50_ms': 8.764, 'p95_ms': 694.738, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'after_http_rss_delta_bytes': 12345344, 'reused': True}
15:27  2 users, load averages: 811.93 744.74 555.96
```

```text
15:29  2 users, load averages: 284.53 591.23 517.94
139 objects imported automatically (use -v 2 for details).

{'phone_groups': 10000, 'combined_rss_delta_bytes': 11128832, 'rows': 10000, 'terms': 40125, 'router_bm25_build_ms': 8767.79, 'sounds_build_ms': 1341.24, 'rss_delta_bytes': 8310784, 'core': {'n': 100, 'p50_ms': 0.361, 'p95_ms': 22.964, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}}
{'phone_groups': 10000, 'combined_rss_delta_bytes': 11128832, 'rows': 10000, 'terms': 40125, 'router_bm25_build_ms': 8767.79, 'sounds_build_ms': 1341.24, 'rss_delta_bytes': 8310784, 'core': {'n': 100, 'p50_ms': 0.361, 'p95_ms': 22.964, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'entries': {'n': 100, 'p50_ms': 7.301, 'p95_ms': 333.556, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'suggestions': {'n': 100, 'p50_ms': 7.962, 'p95_ms': 70.578, 'counts': [1, 8, 8, 1]}, 'entries_repeat': {'n': 100, 'p50_ms': 4.191, 'p95_ms': 9.688, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'suggestions_repeat': {'n': 100, 'p50_ms': 4.498, 'p95_ms': 11.579, 'counts': [1, 8, 8, 1]}, 'h5_params': {'n': 100, 'p50_ms': 3.849, 'p95_ms': 235.635, 'counts': [1, 1, 1, 1, 1, 1, 16, 2, 1, 0]}, 'after_http_rss_delta_bytes': 30732288, 'reused': True}
15:29  2 users, load averages: 358.30 569.73 513.91
```
