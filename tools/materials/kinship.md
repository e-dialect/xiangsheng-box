# 按方言与分片修订亲属称谓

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
