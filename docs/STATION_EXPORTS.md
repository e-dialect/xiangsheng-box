# 地区构建与导出

乡声集盒前端共用一套源码。地区清单位于 `frontend/profiles/stations.json`，当前包含乡声集盒 `box` 和兴化语记 `pxm`。

```sh
cd frontend
yarn build:region --list
yarn build:region pxm
yarn build:region box h5 --env test
yarn build:region --region pxm --platform mp-weixin --env production
yarn build:region pxm --env test --dry-run
```

省略平台时导出 H5 和微信小程序两端，等同于指定 `all`。省略环境时使用 `production`。加上 `--dry-run` 会校验并打印解析后的配置，不启动构建。原有的 `yarn build:station --station <地区> --platform <平台> --env <环境>` 和 `yarn build:pxm`、`yarn build:pxm:h5`、`yarn build:pxm:mp-weixin` 继续可用。

## 新增地区

在 `frontend/profiles/stations.json` 增加一个对象。地区 ID 以小写字母开头，最多 40 个字符，可包含小写字母、数字和连字符。配置包含产品名 `name`、小程序 `appid`、两种环境的网页后端 `api` 和 H5 地址 `h5`。AppID 可以是一份共享值，也可以按 `test` 和 `production` 分别填写。地区版还要指定已有方言完整路径 `dialect`，例如 `闽.莆仙`。只有全站版 `box` 留空。可选字段包括 `mini_api`、`separate_mini_api`、`credit` 和 `icon`。小程序 API 默认继承网页 API。将 `separate_mini_api` 设为 `true` 后，构建含小程序的平台组合时会校验两个 API 主机名不同。

```json
{
  "sample-region": {
    "name": "示例地区",
    "appid": { "test": "wx0000000000000002", "production": "wx0000000000000002" },
    "api": { "test": "https://api.test.example.org", "production": "https://api.example.org" },
    "mini_api": { "test": "https://mp-api.test.example.org", "production": "https://mp-api.example.org" },
    "h5": { "test": "https://test.example.org/demo/", "production": "https://example.org/demo/" },
    "separate_mini_api": true,
    "credit": "powered by 乡声集盒",
    "dialect": "示例方言",
    "icon": "https://example.org/logo.png"
  }
}
```

API 和 H5 地址使用 HTTPS，且不得包含凭据、查询或片段。API 最终按源地址使用。H5 地址可包含部署路径，编译时将该路径写入路由和静态资源前缀。

环境变量前缀为 `STATION_<地区>_`，地区 ID 转大写，连字符写作下划线。可覆盖的字段为 `MINI_APPID`、`API_URL`、`MP_API_URL`、`H5_BASE`、`TITLE` 和 `ICON`。例如先读取 `STATION_SAMPLE_REGION_TEST_API_URL`，然后读取通用的 `STATION_SAMPLE_REGION_API_URL`，最后使用清单的 `api.test`。若主机只登记在另一个环境，构建会拒绝使用。可选的 `fixed_endpoints` 列出必须使用清单地址的环境。兴化语记将 `test` 加入该列表，网页 API、小程序 API 和 H5 地址都必须与清单一致。这些配置会写入客户端或导出清单，只放可公开的标识和地址。

构建向前端传入 `VITE_BOX_STATION` 和 `VITE_BOX_PRODUCT_PROFILE` 作为地区 ID，`VITE_PRODUCT_NAME`、`VITE_PRODUCT_CREDIT`、`VITE_PRODUCT_DIALECT` 和 `VITE_PRODUCT_ICON` 作为产品标识，`VITE_STATION_ICON` 也使用同一图标。两端的 `VITE_BACKEND_URL` 分别取网页和小程序 API，`VITE_H5_BASE_URL` 使用该地区和环境的 H5 地址。小程序 AppID 写入临时的 uni-app manifest。

## 登记后端范围

Compose 将同一份清单只读挂到 Django。其他部署可将清单提供给后端，并指定 `BOX_STATION_REGISTRY` 文件路径。通过 `BOX_STATION_ENV` 选择 `test` 或 `production`，默认与后端环境一致。更新清单后重启后端，加载该环境的地区、网页和小程序域名。各站使用不同的域名。需要在两个端实施不同权限时，给小程序单独的 API 主机并设置 `separate_mini_api`。同一域名不能同时绑定不同地区或两类 API。

请在 Django 登记同编号的产品站点，并为现有方言树中的目标地区分配角色和开关。清单不创建方言或授权。无清单时可显式维护 `BOX_STATION_ROOTS`、`BOX_STATION_HOSTS`、`BOX_MINI_API_HOSTS`。构建时用环境变量改地址也要同步网关与后端映射。只有配置和目标地区一致时才发布。

## GitHub Actions

手动运行 `Build regional station exports`。可以从 `station` 下拉菜单选地区，也可以在可选的 `region` 文本框输入目标提交已登记的地区 ID，文本框有值时优先。新增地区加入清单后即可通过文本框构建。要把新增地区同步进 GitHub 的静态下拉菜单，在 `frontend` 执行 `yarn build:region --sync-workflow`，该命令会自动更新下拉选项。

Actions 使用同样的仓库变量命名和环境优先级。工作流要求选中提交已有成功的 CI 运行，构建后上传该次导出目录供下载。微信上传与 H5 部署需要在相应平台完成。

## 兴化语记的 API 入口

正式环境的网页与小程序分别走 `api.pxm.example.invalid` 和 `mp-api.pxm.example.invalid`，测试环境对应 `api.pxm.test.example.invalid` 和 `mp-api.pxm.test.example.invalid`。两端指向同一个 Django 服务，由网关传递可信的原主机名，再由后端的 `BOX_STATION_HOSTS` 和 `BOX_MINI_API_HOSTS` 固定地区与客户端限制。修改域名时同步 DNS、证书、H5 来源配置、CORS 和微信合法域名，并确认 AppID 的实际归属与主体。

## 产物

构建在前端临时副本中进行，单独为选定地区写入源码清单，排除本地 `.env` 文件。正式产物写入 `frontend/dist/exports/<地区>/<版本>/`，测试产物写入 `frontend/dist/exports/<地区>/test/<版本>/`。每个平台提供一个目录和通过完整性测试的 ZIP。旁边的 `build-manifest.json` 记录环境、解析后的地址、AppID、版本、来源提交、工作区状态以及每个产物文件的 SHA-256。`export_path` 是相对于 `frontend/` 的路径，供脚本定位本次导出。

微信小程序的 `mini_program_bytes` 分别列出主包 `main` 和各分包 `subpackages` 的未压缩文件字节数。可在本地或 GitHub Actions 下载后核对增长，正式上传前还要在微信开发者工具中确认实际包体积。

重新导出同一地区、环境和版本会替换此前的导出目录。要同时保留两个平台，使用 `all`。若旧版测试产物仍在正式目录，构建会保留它，移走后即可继续正式构建。发布前解压 ZIP，将静态文件交给 H5 托管平台，或将小程序项目交给微信开发者工具。
