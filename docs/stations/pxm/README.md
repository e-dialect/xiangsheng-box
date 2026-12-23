# 兴化语记

这是乡声集盒面向莆仙话的[分站](../README.md)。读者进入同一套[听、查、录、我](../../platform/product.md)页面，沿用平台账号、投稿与管理流程。本站使用“兴化语记”作为站名，技术致谢只在需要说明平台关系的地方展示。

| 配置 | 本站取值或行为 |
| --- | --- |
| 分站标识 | `pxm`，用于选择[构建配置](../../../frontend/profiles/stations.json)和已发布的站点版本 |
| 方言限定码 | `闽.莆仙`，范围含该节点下的口音。主口音用于优先显示，不自动缩小听音范围 |
| 拼音方案 | 城里示范音使用[分站配置](../../../frontend/profiles/README.md#puxian-reading-materials)指定的公开目录。旧点位迁入微片后仍按原点核对。教程中的实录仅代表已标明的口音 |
| 对比与投稿 | 可按需查询获准公开的其他地区资料。投稿和管理分别校验目标地区权限 |
| 标音与试听 | 默认拼音采用本站的调号写法，见[标音处理](../../../frontend/src/utils/pronunciationAlignment.js)。个人转写只影响显示。逐字音、连读 IPA 和实录各自保留。只有材料充分时才展示试听与推读 |
| 历史资料 | [旧功能与新入口](legacy-features.md) · [切换与回退](migration.md#cutover) · [数据归属与待办](migration.md#pending) |

<a id="accents"></a>
## 口音和地点

分片依次为大片、小片和微片。实际范围以[公开目录](../../../backend/guantou/lexicon/accents.py)和分片同步预览为准。旧城里属于洋面 → 城里 → 荔城，原仙游城关属于仙溪 → 城关 → 鲤城。沿用已对照旧点的限定码及主键，读者按分片查子树时补入相应已核对的旧点。单点精确命中、发帖、授权和管理员范围仍用原编号。新口音点由有权限的管理员在对应微片下添加。地名目录另行维护。

例如“新县微片”属于莆仙话的北山大片、广业小片。采录行政地点可以在涵江区新县镇，也可以在外地，二者独立。镇内有多种口音时，选择村社或获取坐标均不会替用户设置口音。方言偏好和方言圈的范围也独立，微片偏好不收窄默认的莆仙话圈。

### 方言圈按大片组织

莆仙话的目录按洋面、山海、仙溪、北山、下路等大片展示。切到“全部”可以听全莆仙话的公开录音。总入口不占目录中的一个名额。小片、微片和地点仍可用来选口音、查词与投稿。旧行政分支和点位保留原始关联，旧圈不参加公开分页、搜索或详情，也不把会员自动转到别的圈。莆仙话以外的圈保持各自的目录。

在“听”中，推荐的听音范围与兴化语记的大片目录相互独立。一般站按已选的具体方言点寻找上级圈时，只有分片归属唯一才会进入该大片。按旧片名无法唯一确定的选择回到目录。圈内录音和计数采用同一范围，以发音人使用的口音为准。仅有来源凭据的旧库录音沿用“莆田”对应城里、“仙游”对应城关的约定。新录音不会按大地名猜口音。

标签在莆仙话视角默认保留能区分口音的上级和分支，例如“洋面 · 城里”。选口音默认到微片，必要时继续选择片内地点。查阅[口音与行政地点](../../platform/dialects.md)和[阅读规则](../../platform/reading.md)了解地图、隐私和推读标记。

## 构建与资料接入

在 `frontend/` 下执行以下命令，先检查网页配置，再按需导出小程序。两端使用[同一套构建命令](../build.md)。

```sh
yarn build:region --region pxm --platform h5 --env test --dry-run
yarn build:region --region pxm --platform mp-weixin --env test
```

仓库的 `.invalid` 地址和示例 AppID 仅供演示。在部署副本中登记实际 H5、网页 API 和小程序 API。示例要求两个 API 主机分开，测试环境的固定地址须与清单一致。发布前核对 DNS、证书、来源限制和微信请求域名。

- [前端资料](../../../frontend/profiles/README.md)通过 `STATION_MATERIALS_FILE` 进入构建产物，只能使用已获准向客户端分发的内容。
- [后端资料](../../../backend/guantou/PUBLIC_MATERIALS.md)由 `BOX_PUBLIC_MATERIALS_DIR` 指向外部目录。按[莆仙资料核对说明](../../../tools/materials/puxian/README.md)准备输入。空库不会自动获得原书、地名目录或模型。
- 迁移原始记录与账户时另按[迁移核对清单](migration.md)操作。PLPT 沿用历史编号，同时接受[后端签发](../../../backend/guantou/exams/models.py)的新编号。格式见[查验逻辑](../../../frontend/src/services/exams.js)。签发和撤销仍由获授权人员在后台完成。

### 更新顺序

先完成数据库迁移，按[后端资料接入](../../../backend/guantou/PUBLIC_MATERIALS.md)配置外部目录，确认已有方言与行政地点已安装。运行 `python manage.py sync_puxian_profiles_v2 --include-zones` 检查分片变更。确认后在同一命令加 `--apply --confirm <预览摘要>`。再运行 `python manage.py load_putian_place_directory`，核对地名来源及变更量后加 `--apply`。遇到版本或既有代码冲突先核对，不覆盖。再次预览应无新建或更新。站点部署先备份并核对目标环境。

同步时 `sync_puxian_profiles_v2 --include-zones` 同时报告 `circles_created`。确认后只补建缺少的大片圈，保留已有圈子的名称、启停状态和成员。前端的切换按钮使用圈子编号，方言编号仅用于筛选和投稿。

新库和仅同步介绍的库仍可显示旧目录。如果只启用公开分片，先预览 `python manage.py sync_puxian_profiles_v2 --public-directory`，核对 `circles_created` 和 `unmatched_points`，再用同样的参数加 `--apply --confirm <预览摘要>`。该模式只同步仓库公开的层级、名称和已核对旧点对应，新建缺少的大片圈。原库没有对应限定码的旧点不会补建，未来按已核对的地点资料安装后可再次同步。原有口音简介、外部引用、成员、授权和采录地点保持原值。

公开种子保留自历史分片目录提交 `167b6077` 的 5 大片、15 小片、50 微片，以及 68 个旧方言限定码与微片代码的对应。旧行政分支或地名不能代替这份对照。已有获准使用的完整资料时，可以继续使用 `--include-zones` 同步介绍和具体说明，沿用已建分片和圈子编号。

同步后，在本站验证 `GET /circles/` 返回已启用的大片圈，`GET /circles/?station_root=true` 返回“全部”的单独入口。以根圈详情中的 `navigation.divisions` 核对可切换的圈子编号。`GET /dialects/{id}/?expand=children` 返回实际方言树，`children_count` 同时计入保留的旧分支。
