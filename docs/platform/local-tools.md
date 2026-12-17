# 地方资料与工具

[拼音方案、按音查字和口音挑战](../../frontend/src/pages/phonology/filter.vue)按所选方言请求 `GET /local-tools/`。亲属称谓在[官方集盒](../../frontend/src/pages/collections/details.vue)中提供关系计算视图。管理员按方言发布资料版本，用户使用同一套页面及计算逻辑。

| 资料 | 主要字段与运行方式 | 示例结构 |
| --- | --- | --- |
| 拼音与声韵调 | `sections` 保存分组，行内可填 `form`、`ipa`、例字及对应词条或录音。`sound_rows` 按同一条记录的声母、韵母、调类过滤。仅明确列在 `also_for` 的下级可沿用上级资料 | [pinyin.json](../../backend/guantou/localtools/examples/pinyin.json) |
| 练习题 | `prompt`、`options`、从零计的 `answer` 和 `explanation`。分享指向已发布的方言和版本，打开时从第一题开始。题集与正式证书独立 | [quiz.json](../../backend/guantou/localtools/examples/quiz.json) |
| 亲属关系 | `selfId`、`nodes`、`terms` 及关系规则。名称可关联正式词条和读音。有权使用且上级声明 `allow_as_reference` 时可作参考 | [kinship.json](../../backend/guantou/localtools/examples/kinship.json) |

文件只示意结构。示例中的具体方言、发音、编号与适用范围不能照搬到其他地区。读者界面只应播放可访问的录音或预检通过的合成音。亲属计算受关系模型和可用资料限制，缺失或存在多解时保留候选。

## 口音对比资料

[口音对比页](../../frontend/src/pages/phonology/accents.vue)使用站点可见的口音目录。为[前端题目资料](../../frontend/profiles/README.md)声明 `accentRoot`，其值必须匹配目录返回的方言根。点位使用该根下的相对路径。不同方言中的同名点不能借用对方的题目或示例。此配置不会创建服务端调查目录。当前目录的数据限制见[分站清单](../stations/pxm/migration.md#pending)。

## 发布和恢复

1. 在 Django 后台为编辑者分配对应方言点的资料权限。产品站点的编辑权限、地区资料权限和词条整理授权分别核对。下级方言点需要相应的编辑授权。
2. 建立资料包，新增草稿。填写适用口音、标题、公开出处与后台权利依据。可手工编辑或导入 JSON。在 `backend/guantou` 运行 `python manage.py import_local_material --help` 可查看导入方式。
3. 预览并检查例词、录音是否公开及与读音相符。题目答案、称谓路径、方言范围和来源确认后再发布。发布版本保留历史，修订时新建草稿。
4. 恢复时重新选择已发布版本。下架有问题的版本后，复查旧分享和下级引用。普通页面缺资料时隐藏相应操作或给出空态，不能悄悄改用另一个站点的结果。

[后台发布流程](../../backend/guantou/localtools/README.md) · [服务端路由](../../backend/guantou/localtools/urls.py) · [能力判断](../../backend/guantou/lexicon/capabilities.py) · [页面工具服务](../../frontend/src/services/localTools.js) · [资料边界](../../ASSET_BOUNDARIES.md)
