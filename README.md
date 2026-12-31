# 乡声集盒

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/e-dialect/xiangsheng-box)

乡声集盒是“乡声万语”面向公众的地方语言工具与共建平台。用它可以听真人录音、查一个家乡词、比较各地说法，也可以给还没有规范写法的说法留一段声音。

[听乡音、查词条、录语料、我的账户](docs/platform/product.md)是平台的常用入口。读者看到的一个词条可以汇集多份材料，整理员仍能分别校订原始记录、释义和读音。[查词与读音](docs/platform/reading.md)说明如何保留各自的来源。

## 一套平台，多种入口

方言、方言圈和分站各有用途。方言标明说话方式，方言圈决定想听的范围，分站提供品牌和默认入口。**兴化语记是乡声集盒的莆仙话入口**。通用站也可以查莆仙话。接入一种新的方言时，可以先提供资料，再按需开设分站。

| 我要做什么 | 从这里开始 |
| --- | --- |
| 了解平台或找功能 | [文档首页](docs/README.md) · [通用能力](docs/platform/README.md) · [产品路线](docs/roadmap/README.md) |
| 从 URL 找页面或接口 | [路由和源码](docs/platform/routes.md) · [前端模块](frontend/src/pages/README.md) · [后端模块](backend/guantou/README.md) · [公开 API](docs/api/README.md) |
| 整理方言和资料 | [口音与地点](docs/platform/dialects.md) · [审核](docs/platform/curation.md) · [外部资料](backend/guantou/PUBLIC_MATERIALS.md) |
| 开设分站 | [接入流程](docs/stations/README.md) · [构建导出](docs/stations/build.md) · [兴化语记示例](docs/stations/pxm/README.md) |
| 参加共建 | [贡献入门](docs/contributing/README.md) · [贡献规则](CONTRIBUTING.md) · [阶段计划](docs/roadmap/spring-2027.md) · [待办](docs/TODO.md) |

## 本地启动

仅在本地开发目录运行。先用 `docker compose config --images` 核对镜像名。若环境中有发布标签或摘要，请勿执行 `build` 或 `up --build`，以免覆盖本地同名标签或误用部署配置。

```sh
test -f .env || cp .env.example .env
docker compose up --build
```

在另一个终端用 `docker compose ps` 查看网页和后端的实际端口，按[部署说明](docs/platform/deployment.md)访问本地服务。默认运行数据保存在 `data/backend/`。公开仓库不提供词库、书籍、用户资料、录音或模型权重。空库可以运行，依赖地方资料的功能需要另行配置。

单独启动后端或前端时，按[开发指南](docs/platform/development.md)准备环境。所需版本见 [Python 配置](.python-version)和 [Node.js 配置](.nvmrc)。安装前端依赖后，可以先检查分站参数和产物路径。

```sh
cd frontend
yarn build:region --list
yarn build:region --region pxm --platform h5 --env test --dry-run
```

### 切换构建依赖源

默认使用官方源。国内网络可以只为本次构建切换，也可以在本地 `.env` 设置 `BOX_BUILD_MIRROR=cn`。命令行设置优先，空值和其他取值会使构建失败。

```sh
# 在子 shell 中只改下一行的 cn 或 official，分别使用独立的本地标签。
(
  export BOX_BUILD_MIRROR=cn
  export BACKEND_IMAGE="box-local/backend:$BOX_BUILD_MIRROR"
  export FRONTEND_IMAGE="box-local/frontend:$BOX_BUILD_MIRROR"
  docker compose --env-file .env.example config --images &&
  docker compose --env-file .env.example build backend frontend
)
```

| 构建参数 | Debian 与安全更新 | Python | 前端 Yarn Classic |
| --- | --- | --- | --- |
| `official`（默认、CI） | deb.debian.org | pypi.org | registry.npmjs.org |
| `cn` | repo.huaweicloud.com | mirrors.aliyun.com | registry.npmmirror.com |

两份 Compose 配置都支持该参数。直接用 Docker 构建时传 `--build-arg BOX_BUILD_MIRROR=cn`。切换会分别缓存依赖层。两种模式使用 HTTPS 和 Debian 签名校验，Yarn 只在临时副本中替换下载域名，保留锁定版本和完整性校验。源不可用时构建报错。镜像同步可能滞后，Python 版本范围内的实际解析结果可能不同。

该开关只影响包下载。Compose 仍按 `BACKEND_IMAGE` 和 `FRONTEND_IMAGE` 标记构建结果，项目名不能隔离显式标签。上例只构建，不启动服务。

**恢复预选 CI 镜像**时，按[发布清单](docs/platform/images.md)将部署环境的两个镜像引用固定为各自的 `仓库@sha256:清单摘要`，用 `docker compose config --images` 核对后执行 `docker compose pull backend frontend`。比对镜像 ID 与清单的 `configDigest` 及源码修订，勿依赖本地同名标签。完成迁移兼容、备份及回退验收后，才可在获批的部署环境用 `docker compose up -d --no-build --pull never backend frontend`。

若拉取 Docker Hub 基础镜像受限，请另按运维规范为 Docker daemon 或 BuildKit 配置可信代理，切勿将凭据写入构建参数。

## 参与项目

欢迎参与资料核对、体验反馈、文档、开发和测试。初次使用 Git 的贡献者可先试试[协作练习场](https://github.com/e-dialect/code-contributing-practice)。提交采用 [Conventional Commits](CONTRIBUTING.md)，例如 `docs: 补充方言介绍的填写方法`。提交前请按[检查指南](docs/platform/testing.md)核对受影响的功能。

## 许可证

本仓库中由 e-dialect 有权授权的原创软件代码，除另有说明外，采用
**GNU Affero General Public License v3.0 only（`AGPL-3.0-only`）**发布。

AGPL 允许包括商业场景在内的使用，但使用者须遵守其全部条款。无法或不希望遵守
AGPL 条款的组织，可以联系项目维护者了解替代商业许可。

软件许可证不自动适用于数据集、语料、词典内容、录音、用户提交、模型权重、商标、
Logo 或其他单独标识的资产。第三方组件继续适用原许可证。详见
[`LICENSING.md`](LICENSING.md)、[`ASSET_BOUNDARIES.md`](ASSET_BOUNDARIES.md) 和
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
