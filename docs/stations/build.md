# 地区构建与导出

乡声集盒前端共用一套源码。从[地区清单](../../frontend/profiles/stations.json)选取要构建的入口。使用 `--list` 查看可用标识。以下用通用站和[兴化语记](pxm/README.md)举例。

```sh
cd frontend
yarn build:region --list
yarn build:region pxm
yarn build:region box h5 --env test
yarn build:region --region pxm --platform mp-weixin --env production
yarn build:region pxm --env test --dry-run
```

省略平台时导出 H5 和微信小程序两端，等同于指定 `all`。省略环境时使用 `production`。加上 `--dry-run` 会校验并打印解析后的配置，不启动构建。新增地区直接使用同一命令，替换地区参数即可。

## 新增地区

在 `frontend/profiles/stations.json` 增加一个对象。地区 ID 以小写字母开头，可包含小写字母、数字和连字符。命名与长度由[构建脚本](../../frontend/scripts/build-station.mjs)校验。配置包含产品名 `name`、小程序 `appid`、两种环境的网页后端 `api` 和 H5 地址 `h5`。AppID 可以是一份共享值，也可以按 `test` 和 `production` 分别填写。地区版还要指定已有方言完整路径 `dialect`，例如 `闽.莆仙`。只有全站版 `box` 留空。可选字段包括 `mini_api`、`separate_mini_api`、`credit` 和 `icon`。微信小程序 API 默认继承网页 API。将 `separate_mini_api` 设为 `true` 后，构建含小程序的平台组合时会校验两个 API 主机名不同。

字段示例直接看[清单中的地区配置](../../frontend/profiles/stations.json)，可选口音资料见[前端资料说明](../../frontend/profiles/README.md)。构建出错时先看[各插件的职责](../../frontend/build/README.md)。

API 和 H5 地址使用 HTTPS，且不得包含凭据、查询或片段。API 最终按源地址使用。H5 地址可包含部署路径，编译时将该路径写入路由和静态资源前缀。

环境变量前缀为 `STATION_<地区>_`，地区 ID 转大写，连字符写作下划线。可覆盖的字段为 `MINI_APPID`、`API_URL`、`MP_API_URL`、`H5_BASE`、`TITLE` 和 `ICON`。例如先读取 `STATION_SAMPLE_REGION_TEST_API_URL`，然后读取通用的 `STATION_SAMPLE_REGION_API_URL`，最后使用清单的 `api.test`。若主机只登记在另一个环境，构建会拒绝使用。可选的 `fixed_endpoints` 列出必须使用清单地址的环境。列入固定环境后，网页 API、小程序 API 和 H5 地址都必须与清单一致。这些配置会写入客户端或导出清单，只放可公开的标识和地址。

构建向前端传入 `VITE_BOX_STATION` 和 `VITE_BOX_PRODUCT_PROFILE` 作为地区 ID，`VITE_PRODUCT_NAME`、`VITE_PRODUCT_CREDIT`、`VITE_PRODUCT_DIALECT` 和 `VITE_PRODUCT_ICON` 作为产品标识，`VITE_STATION_ICON` 也使用同一图标。两端的 `VITE_BACKEND_URL` 分别取网页和小程序 API，`VITE_H5_BASE_URL` 使用该地区和环境的 H5 地址。小程序 AppID 写入临时的 uni-app manifest。

## 小红书分站

导出前先为对应站点和环境开通独立的 HTTPS 网关，保留请求的原始 Host，并在前后端共用的站点清单中填写 `xhs_api.test` 或 `xhs_api.production`。只填小写域名的 HTTPS 源地址，不带端口、路径、查询或凭据。Django 从 `BOX_STATION_REGISTRY` 和 `BOX_STATION_ENV` 读取清单，按域名固定站点及平台。微信沿用 `mini_api`，两个专用域名不能与网页或其他站点共用。客户端平台提示不能改变网关绑定。

配置 `xhs_appid` 或对应环境的 `STATION_<地区>_<环境>_XHS_APPID` 后，可先用 `yarn build:region pxm mp-xhs --env test --dry-run` 核对 `xhs_api_origin`。仓库示例未开通小红书域名，指定 `mp-xhs` 的单端和组合导出都会在编译前停止。默认 `all` 仍只构建 H5 和微信。编译完成后还需真机验证登录、分享与接收，并按平台要求完成审核。

## 登记后端范围

Compose 将同一份清单只读挂到 Django。其他部署可将清单提供给后端，并指定 `BOX_STATION_REGISTRY` 文件路径。通过 `BOX_STATION_ENV` 选择 `test` 或 `production`，默认与后端环境一致。更新清单后重启后端，加载该环境的地区、网页和小程序域名。各站使用不同的域名。需要在两个端实施不同权限时，给小程序单独的 API 主机并设置 `separate_mini_api`。同一域名不能同时绑定不同地区或两类 API。

生产环境只从当前环境的清单、公开后端地址及显式绑定读取对外主机名，不沿用开发环境的示例域名。绑定必须是精确的主机名。接纳主机不会自动放开跨域请求或 CSRF 信任。只有综合站（`box` 或 `general`）可不限方言范围。其他站点如果没有配置方言根，或方言树中找不到对应节点，请求会返回 503。

请在 Django 登记同编号的产品站点，并为现有方言树中的目标地区分配角色和开关。清单不创建方言或授权。无清单时可显式维护 `BOX_STATION_ROOTS`、`BOX_STATION_HOSTS`、`BOX_MINI_API_HOSTS`。构建时用环境变量改地址也要同步网关与后端映射。只有配置和目标地区一致时才发布。

## GitHub Actions

手动运行 `Build regional station exports`。可以从 `station` 下拉菜单选地区，也可以在可选的 `region` 文本框输入目标提交已登记的地区 ID，文本框有值时优先。新增地区加入清单后即可通过文本框构建。要把新增地区同步进 GitHub 的静态下拉菜单，在 `frontend` 执行 `yarn build:region --sync-workflow`，该命令会自动更新下拉选项。

Actions 使用同样的仓库变量命名和环境优先级。工作流要求选中提交已有成功的 CI 运行，构建后上传该次导出目录供下载。微信上传与 H5 部署需要在相应平台完成。

各地部署时的域名和应用标识都需要单独配置。示例清单使用保留域名和占位编号，参阅[兴化语记配置](pxm/README.md)。

## 产物

构建在前端临时副本中进行，单独为选定地区写入源码清单，排除本地 `.env` 文件。正式产物写入 `frontend/dist/exports/<地区>/<版本>/`，测试产物写入 `frontend/dist/exports/<地区>/test/<版本>/`。每个平台提供一个目录和通过完整性测试的 ZIP。旁边的 `build-manifest.json` 记录环境、解析后的地址、AppID、版本、来源提交、工作区状态以及每个产物文件的 SHA-256。`export_path` 是相对于 `frontend/` 的路径，供脚本定位本次导出。

微信小程序的 `mini_program_bytes` 分别列出主包 `main` 和各分包 `subpackages` 的未压缩文件字节数。可在本地或 GitHub Actions 下载后核对增长，正式上传前还要在微信开发者工具中确认实际包体积。

重新导出同一地区、环境和版本会替换此前的导出目录。要同时保留两个平台，使用 `all`。若旧版测试产物仍在正式目录，构建会保留它，移走后即可继续正式构建。发布前解压 ZIP，将静态文件交给 H5 托管平台，或将小程序项目交给微信开发者工具。
