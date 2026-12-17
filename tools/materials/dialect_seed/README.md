# 方言点种子数据

从独立提供的 JSON 或 CSV 导入方言树。请自行准备有权使用的记录。

## 输入格式

外部 JSON/CSV 使用以下字段：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `key` | 是 | 仅在输入文件内使用的稳定 source key |
| `code` | 是 | 同级唯一短码，不得含点、斜杠或空白。长度以[导入校验](seed_dialects.py)为准 |
| `name` | 是 | 展示名称 |
| `parent` | 否 | 文件内父节点 `key`，或已落库父节点的完整限定码 |
| `sort_order` | 否 | 同级人工顺序，省略时沿用导入器默认值 |
| `description` | 否 | 方言点说明 |
| `aliases` | 否 | 历史完整限定码数组，默认空数组 |
| `external_refs` | 否 | 真实外部标识或链接对象，默认空对象 |

JSON 中 `aliases` 必须是字符串数组，`external_refs` 必须是对象。CSV 适合不使用这两个结构化字段的简单输入。
输入包含表格之外的字段时会校验失败，避免拼写错误或无效数据被静默忽略。

## 运行

在仓库根目录执行：

```bash
python -m tools.materials.dialect_seed.seed_dialects --input path/to/dialects.json --dry-run
python -m tools.materials.dialect_seed.seed_dialects --input path/to/dialects.json
```

脚本通过 `DJANGO_SETTINGS_MODULE=config.settings` 引导 ORM。如需使用其它 SQLite 数据库，设置 `SQLITE_PATH`。
