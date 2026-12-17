# 乡声集盒

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/e-dialect/xiangsheng-box)

乡声集盒是“乡声万语”面向普通用户的地方语言工具与共建平台。

我们希望它首先是一个**真的有人愿意用的地方语言产品**：查一个家乡词、听真人怎么说、录下自己或家人的说法、比较不同地方的表达。与此同时，这些自然发生的使用与贡献，也能逐渐沉淀为有来源、有地域背景、可以继续整理的语言资料。

当前重点试点是莆仙方言，“兴化语记”是面向用户的旗舰地方入口；核心产品与数据模型则从一开始就面向多种方言、地方语言与民族语言扩展。

> **会写代码、懂产品、会说家乡话、手里有地方资料，都可以成为贡献者。**

如果你第一次来到这里，不需要先读懂全部领域模型。可以先从 [Contributor Onboarding](docs/CONTRIBUTOR_ONBOARDING.md) 开始，或者直接在 Issues 里告诉我们你想解决的问题。

本仓库是旧 `e-dialect/hinghwa-dict-v2` 的正式替代项目；旧仓库已经停止维护并归档。

乡声集盒用 Entry / Recording V2 保存可追溯的记录。一张读者看到的词条可以来自多条独立记录，录音也可以先以原始大意提交，再由整理员补充写法、编号义、地区读音和证据。详见[查词、读音与口音选择](docs/READING_PRESENTATION.md)。

## 当前结构

- 核心实体为 `Entry / EntrySense / WritingForm / Concept / PronunciationVariant / Recording / RecordingEntryLink / EvidenceRecord / UsageAttestation / Dialect`。
- 资源 API 使用根路径，例如 `/entries/`、`/recordings/`、`/recording-entry-links/`；旧 Can/Nameplate/Flavor/Package 公共接口已经退役。
- 一级导航为“听 / 查 / 录 / 我”。“我”是完整账户中心，并按授权显示整理入口。
- 材料处理脚本按地域归档在 `tools/materials/`；旧数据库只作为可追溯归档和导入来源，不再是运行时产品模型。

## 参与项目

贡献不只意味着写代码。前后端、测试、部署、数据导入、搜索体验、方言核对、资料来源整理、真实用户反馈和文档改进都很重要。

如果你还不熟悉 Git / GitHub，可以先去 [E-Dialect Git / GitHub 协作练习场](https://github.com/e-dialect/code-contributing-practice) 完成一次完整的 Fork → commit → Pull Request 练习。

## 文档

你不需要在第一天读完全部文档。按当前目标从以下入口开始。

### 第一次了解项目

1. [长期产品路线](docs/PRODUCT_ROADMAP.md)
2. [2027 春节冲刺](docs/SPRING_FESTIVAL_2027.md)
3. [Contributor Onboarding](docs/CONTRIBUTOR_ONBOARDING.md)

### 开始认领任务

- [AI-native Contributor](docs/AI_NATIVE_CONTRIBUTION.md)
- [Work Package Guide](docs/WORK_PACKAGE_GUIDE.md)
- [乡声共创 / Dialect Experience](docs/CONTRIBUTOR_TRACK_EXPERIENCE.md)
- [方言数字基建 / Dialect Commons](docs/CONTRIBUTOR_TRACK_COMMONS.md)

### 工程参考

- [产品设计](docs/PRODUCT_DESIGN.md)
- [地区站与可选资料](docs/HINGHWA.md)
- [方言介绍与分片](docs/DIALECT_PROFILES.md)
- [查词、读音与口音选择](docs/READING_PRESENTATION.md)
- [架构说明](docs/ARCHITECTURE.md)
- [API 约定](docs/API.md)
- [身份、游客与审计开发指南](docs/AUTH_AUDIT_GUIDE.md)
- [开发指南](docs/DEVELOPMENT.md)
- [测试说明](docs/TESTING.md)
- [部署说明](docs/DEPLOYMENT.md)
- [兴化语记迁移](docs/HINGHWA_STATION_MIGRATION.md)
- [兴化语记](docs/HINGHWA.md)
- [历史视觉/交互参考](docs/references/README.md)
- [贡献说明](CONTRIBUTING.md)

协作提交请遵循 [贡献说明](CONTRIBUTING.md) 中的 Conventional Commits 风格提交信息：`type: summary` 或 `type(scope): summary`。

## Docker 启动

普通 Docker Compose 会启动前端静态 nginx 和后端 Django，前端通过 `FRONTEND_BACKEND_URL` 访问后端：

```bash
cp .env.example .env
docker compose up --build
```

默认访问：

- 前端：http://localhost:8181
- 后端：http://localhost:8000

如果想用本地域名分流，可以启动 Traefik 版本：

```bash
docker compose -f docker-compose.traefik.yml up --build
```

默认访问：

- 前端：http://guantou.localhost
- 后端：http://api.guantou.localhost

Traefik 只按域名分流，不按 path 前缀分流。前端 nginx 已配置 SPA fallback，直接打开 `http://guantou.localhost/pages/entries/details?id=1` 这类页面路径也会返回 H5 入口。

后端容器启动时会自动执行数据库迁移，运行数据默认挂载到 `data/backend/`。

## 本地开发

后端使用 Python 3.12：

```bash
cd backend/guantou
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

前端使用 Node 22 和 Yarn：

```bash
cd frontend
yarn install --frozen-lockfile --production=false
yarn dev:h5
```

根目录可一键安装开发依赖：

```bash
make setup
```

## 测试

```bash
cd backend/guantou
python manage.py test guantou announcements user siteconfig files inbox audit
black --check announcements guantou user siteconfig files inbox audit utils config

cd ../../frontend
yarn lint
yarn test:unit
yarn build
yarn build:mp-weixin

cd ..
docker compose config
docker compose -f docker-compose.traefik.yml config
```

## 产品原则

- 词条是读者查到的一种说法。同一写法、同一口音、同一读音合并展示。搜索先按写法给入口。各地有依据的对应读法归为一组，点开按口音看原读和不同解释。
- 浏览先找本地记录，再按本地规则推读，缺少依据时逐级向上找。推读标「推」。精确查音、原声和地图保留真实口音。
- 记录是可独立修订和追溯的数据库对象。多本书、不同投稿可分别保留各自的 `Entry`、`EntrySense` 与 `SourceRecord`。展示合并保留每条证据和录音的归属。
- 单字也能成词。查单字时按读音展示释义和字例，文白标记跟随读音。没有独立释义的字音或暂时没有录音的词条也能收录。
- 概念 `Concept` 连接表达同一意思的不同写法和地区读法。相关、近义和上下位关系分别保留。仅有共同概念不能合并词条。
- 一条录音可关联主要词条、句中词和竞争解释，原始大意与来源证据不可被整理结果覆盖。
- 方言点是按需建立的树：默认精确查询，只有显式指定 subtree 时才包含下级方言。
- AI、相似度和社区补证只能提供整理依据，不能自动裁判正字或选主。

## 许可证

本仓库中由 e-dialect 有权授权的原创软件代码，除另有说明外，采用
**GNU Affero General Public License v3.0 only（`AGPL-3.0-only`）**发布。

AGPL 允许包括商业场景在内的使用，但使用者须遵守其全部条款。无法或不希望遵守
AGPL 条款的组织，可以联系项目维护者了解替代商业许可。

软件许可证不自动适用于数据集、语料、词典内容、录音、用户提交、模型权重、商标、
Logo 或其他单独标识的资产。第三方组件继续适用原许可证。详见
[`LICENSING.md`](LICENSING.md)、[`ASSET_BOUNDARIES.md`](ASSET_BOUNDARIES.md) 和
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
