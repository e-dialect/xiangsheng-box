# 方言材料处理工具

本目录只放离线材料处理脚本，不属于 Django 后端运行路径。

## 目录边界

- `common/`：跨方言可复用的小工具，例如文本清洗、字段标准化、CSV/XLSX/JSON 辅助。
- [莆仙资料](puxian/README.md)包含历史记录核对、拼音与 IPA 转写和推读规则入口。
- [听音检索](hinghwa_asr/README.md)说明离线语音处理、模型导出和评测的衔接。
- `puxian/legacy/`：旧莆仙词典 Excel/音频批处理脚本，只作为历史材料处理参考。
- [方言目录](dialect_seed/README.md)说明外部方言点的校验与幂等导入。
- `tests/`：可稳定运行的纯函数测试。legacy 脚本没有 fixture 时不进入 CI。

## 运行测试

```bash
python -m unittest discover tools/materials/tests
```

## legacy 脚本规则

`legacy/` 中的脚本通常依赖固定文件名、固定 Excel 列号或人工后处理步骤。保留它们是为了后续清洗旧材料时可追溯，不表示它们可直接用于新材料。

如果要把某个 legacy 脚本升级为正式工具，应先完成：

- 把硬编码输入输出改成命令行参数。
- 写清输入列、输出文件和适用方言。
- 把方言专属规则放到对应地域模块。
- 给核心转换逻辑补测试。

可运行 legacy 脚本需要单独安装依赖：

```bash
python -m pip install -r tools/materials/requirements.txt
```

## 外部输入

导出包提供处理程序。词目、分类词表、语音、权重、调查点、实测矩阵和转换规则均由操作者在本地另行提供。

| 程序 | 输入 |
| --- | --- |
| `dialect_seed.seed_dialects` | 用 `--input` 指定 JSON 或 CSV。字段见同目录的说明。 |
| `derive_hinghwa_phonology.py` | 传入矩阵 TSV 和 `--config FILE`。配置含 `source`（来源说明）、`samples`（各项含 `column,key,code,label`），可含 `examples`（双字键到两个字符串行号的映射）。 |
| [莆仙拼音与 IPA](puxian/romanization.py) | 使用该模块内置的历史转写规则。适用范围和模糊候选见[模块说明](puxian/README.md)与[转换测试](tests/test_puxian_romanization.py)。 |
| `scripts/build-wordcard-font.py` | scan、build、check 都需要 `--samples FILE`，每行一段有权使用的 UTF-8 测试文本。仍需原字体、许可和匹配的码点。 |
| `scripts/hinghwa_semantics` | 编码器读取 `--model-dir/models.json`。每个模型的字段含 `files`（本地文件名到 SHA-256），子目录名对应模型键。目录中需提供 tokenizer 和 ONNX 文件。聚类及发布另需 `--taxonomy FILE`。每个根行使用 `@key title description`，子类行使用 `key title seed1 seed2 seed3 ...`。发布还需 `--families FILE`，其 `roots` 把历史栏目键映射到当前根类别，选填的 `reserved_topics` 按类别指定 `historical` 与 `parent`。 |
| `scripts/hinghwa_snapshot.py` 和身份投影 | 显式设置 `HINGHWA_ARCHIVE_BOOK_SOURCE_ID`、`HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID` 及获授权 HTTPS 媒体主机 `BOX_AUDIO_HOST`。快照另需与来源库匹配的 `BOX_SOURCE_INSTITUTION_NAME`。 |
| `scripts/puxian_terrain.py` | 提供已获许可的 HGT 栅格目录和 `--bounds WEST SOUTH EAST NORTH`。 |
| `scripts/check-dual-beta-ingress.py` | 提供受测的 `--box`、`--pxm` 地址和公开 `--dialect` 代码。 |
| `scripts/scan-puxian-rare-han.py` | 提供对应外部版本的 `--edition`。 |
| `prepare_hinghwa_legacy_audio.py` | 使用获授权目录和 `BOX_AUDIO_HOST`、正整数 `BOX_AUDIO_COUNT`、`BOX_AUDIO_EDITION`。可指定 `BOX_AUDIO_REFERER`。 |
| `evaluate_hinghwa_phones.py` / `hinghwa_survey_segments.py` | 城区语音包需要 `BOX_PACK_SHA` 和 `BOX_AUDIO_SHA`。调查材料需要 `BOX_SURVEY_MANIFEST` 和 `BOX_SURVEY_MEMBERS`，均为授权输入的 SHA-256。目录内的默认索引是 `local_audio_manifest.json`，可用 `BOX_SURVEY_INDEX` 指定相对路径。切分脚本还需 `--survey-data`、`--model-dir`、`--posteriors`、`--decoder-module`（提供 read_audio 和 ZipaCPU）及输出目录。 |
| ASR 测评和准备 | 方言点可用 `BOX_CITY`、`BOX_CHENGGUAN`、`BOX_YOUYANG` 配置。归属筛选使用 `BOX_SURVEY_POINT`；整词来源使用 `BOX_DISTRICT_SOURCE`。调查训练使用 `BOX_SURVEY_TRAIN_POINTS`（逗号分隔）和 `BOX_SURVEY_HOLDOUT`。 |

原始音频、私密清单、校验值、规则、样本文本与重建产物应保存在各自授权的外部目录。构建字体和衍生模型时，应保留相应的原作者、来源与许可说明。

## 地区规则与地图

- 将 `BOX_PUBLIC_MATERIALS_DIR` 指向含 `reading-scheme.json` 的外部目录。运行 `python -m tools.materials.derive_puxian_rules MATRIX.tsv --config CONFIG.json`，标准输出的 JSON 可填入站点资料的 `puxianRules`。
- 运行 `python -m tools.materials.dialect_seed.build_reading_zones --taxonomy TAXONOMY.json --seed PROFILES.json --output ZONES.json`，输出对象对应 `puxianZones`。两项都是可选的，详见[前端资料配置](../../frontend/profiles/README.md)。
- 行政边界使用 `scripts/puxian_admin.py`。处理经许可的 PBF 文件时同时传入 `--pbf FILE --relations FILE --bounds WEST SOUTH EAST NORTH --size WIDTH HEIGHT --output DIR`。已有合规的边界 GeoJSON 时可用 `--geometry FILE --output DIR` 重新生成图层。

## 按方言与分片修订亲属称谓

[通用转换](common/kinship_revision.py) 只接收有权使用的地方站完整 kinship 草稿格式
（含 rights 的 MaterialRevision 导出）。不能用公开接口裁剪后的 content 或旧词库替代。
Python 3.10+ 标准库即可。在仓库外保存原件及摘要，先手工核定基版、目标方言和修订范围。

```sh
python -m tools.materials.puxian.kinship_revision original.json candidate.json \
  --base "$BASE_VERSION" --sha256 "$BASE_SHA256" --version "$NEW_VERSION"
```

同一输入重复运行只接受相同输出，不覆盖旧文件。遇到未知边、既有拆分、窄义项归属不明、
角色冲突或错误绑定会中止。输出仍是待审草稿，脚本不连接数据库。
核对关系、来源、地域及正反向称呼后，沿[地方资料流程](../../docs/platform/local-tools.md)
预览和验证。恢复时重选并发布先前保留的已核修订，单独下架当前版不会恢复上一版。
不得提交站点输入、输出、录音、书证或映射台账。

[莆仙示例配置](puxian/kinship_revision.py) 的默认范围仅为所列限定码。
其他方言和片区用 `--policies policies.json` 替换整组配置。键为精确限定码，值包含
`evidence` 和各自核定的独立规则。可单独补祖母家系、区分妻姊妹、保留占位或标明适用条件。
同一称谓可显式对应多个角色。旧概念、同形多义或已有义项链接有歧义时先停下核对。

片区间不能按名称或共同前缀继承。来源配置须在 `also_for` 列出目标点，
目标点也须指定 `reference` 和本地核准依据 `evidence`。仅复用已核规则，
实际词形、编号、录音和用法始终取目标点自己的包。参考不传递。
这与读者端上级包的整体参考展示是两项独立操作。

其他方言直接运行通用入口 `python -m tools.materials.common.kinship_revision`，
沿用上例参数并提供 `--policies policies.json`。例如在两个已核小片之间复用一条
语义判定，用目标点的 `forms` 明确登记同一角色的不同词形。下面是合成测试数据。

```json
{
  "C.group.east": {
    "evidence": "来源点核对记录",
    "also_for": ["C.group.west"],
    "sisters": [{"text": "甲", "roles": ["wife-older-sister"], "evidence": "东片义项核对"}]
  },
  "C.group.west": {
    "reference": "C.group.east",
    "evidence": "西片独立核定同一语用条件",
    "forms": [{"role": "wife-sister", "from": "甲", "to": "乙", "evidence": "两点逐义核对记录"}]
  }
}
```

这条规则只用于西片已有的“乙”。不会生成新读音或复制东片的录音。
条件不同时请在目标点独立配置。遇到来源不清、同形歧义、跨角色借用或链式引用就停下核对。
