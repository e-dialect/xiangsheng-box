# 贡献说明

乡声集盒共用一套 Django 后端和 Uni-App 前端。先从[文档首页](docs/README.md)了解结构。通用需求写入[平台文档](docs/platform/README.md)，入口差异、地方资料与历史迁移写入[分站文档](docs/stations/README.md)。按地域整理资料的脚本在 `tools/materials/`，不进入 Django 运行路径。

## 从哪里开始

- 初次参与先读[贡献入门](docs/contributing/README.md)。产品优先级见[路线图](docs/roadmap/README.md)。
- 认领前了解[体验](docs/contributing/experience.md)和[资料](docs/contributing/commons.md)的协作方向、[工作包](docs/contributing/work-packages.md)和 [AI 协作责任](docs/contributing/ai.md)。
- 改页面先看[产品设计](docs/platform/product.md)和[前端指南](docs/platform/frontend.md)，按[路由索引](docs/platform/routes.md)定位文件。
- 改接口、模型或导入流程先看[后端指南](docs/platform/backend.md)、[架构](docs/platform/architecture.md)和[接口契约](docs/api/README.md)。

## 分支与提交

- 分支命名建议使用 `feat/...`、`fix/...`、`docs/...`、`refactor/...`。
- PR 中的提交信息必须使用 Conventional Commits 风格：`type: summary` 或 `type(scope): summary`，例如 `feat(entries): improve pronunciation evidence` 或 `fix(recordings): preserve draft metadata`。
- 常用类型：`feat`、`fix`、`docs`、`test`、`refactor`、`build`、`ci`、`chore`、`revert`。
- `scope` 使用小写英文、数字或短横线，并且必须是有归属的领域或模块，从现有词表里选：`entries`、`recordings`、`collections`、`circles`、`discussion`、`inbox`、`articles`、`curation`、`audit`、`announcements`、`siteconfig`、`themes`、`user`、`search`、`analytics`、`api-contract`、`materials`、`deps`、`ci`。其中 `deps` 只用于依赖清单、锁文件和依赖机器人配置。词表里没有合适的项时，在 PR 描述中说明新 scope 对应哪个目录或领域，再补进本表。
- 不要用阶段、版本或计划代号作 scope（`v2`、`v3`、`phase1`、`M1` 等），也不要用整层名字（`frontend`、`backend`、`core`）：它们不携带责任域信息，changelog 无法据此归类。`feat(v2): …` 是重构期间的历史写法，属于错误示范，不要沿用——`v2_views.py` 之类的旧文件名同理，不构成 scope 依据。「Entry / Recording V2」只在指称领域模型本身时才出现在标题正文里。
- `analytics` 对应 `productanalytics`，`articles` 对应文章内容领域，`discussion` 对应评论与回复领域（例如 `DiscussionThread.vue`）。依赖更新使用 `build(deps)`，依赖机器人生成的 `build(deps-dev)` 与 GitHub Actions 更新的 `ci(deps)` 也是约定格式。
- 一支 PR 确实跨两个领域时，scope 写主要的那个，另一个写在 PR 描述里；不要用「A 与 B」把两件东西拼进标题来回避 scope 选择。
- PR 标题与作者提交信息的首行都不带 issue 引用（如 `#405`、`(#405)` 和 `owner/repo#405`）。在 PR 描述的「Related Issue」中，完整交付用 `Closes #123` 或 `Fixes #123`，部分交付用 `Relates to #123` 并说明剩余范围。GitHub 根据 PR 描述里的关闭关键字处理 issue。GitHub 在 squash 合并时自动添加的 `(#NNN)` 属于合并产物，提交检查适用于 PR 分支上的作者提交。
- PR 分支应保持干净：不要包含 `WIP`、`fixup!`、`squash!`、无关 merge commit 或与本次工作无关的历史提交。仅当治理/发布指令明确要求保留可审计历史且禁止 rebase/force-push 时，可以正常合入当前默认分支；CI 只接受额外 parent 已属于当前 base 历史的同步 merge。
- 仓库初始化提交 `init` 是历史重写时的特例；后续普通提交不使用裸 `init` 或自由格式信息。

## 本地检查

后端：

```bash
cd backend/guantou
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test guantou announcements user siteconfig files inbox audit
black --check announcements guantou user siteconfig files inbox audit utils config
```

前端：

```bash
cd frontend
yarn lint
yarn test:unit
yarn build
yarn build:mp-weixin
```

Docker：

```bash
docker compose config
docker compose -f docker-compose.traefik.yml config
docker compose build backend frontend
```

也可以在根目录运行：

```bash
make check
```

## 旧系统约束

- 不再为旧 `/words`、`/pronunciation` API 增加新客户端功能。
- 涉及方言材料导入或清洗时，先在 `tools/materials/README.md` 说明适用方言、输入输出和依赖，再新增或调整脚本。
- 跨模块规则写在 `docs/platform/`，分站差异放在 `docs/stations/<站点标识>/`。在需要解释调用顺序、授权边界或排错路径的目录补 `README.md`，用相对链接指向实际代码和主文档。变化中的数量、版本和限制从配置或命令获取。[待办](docs/TODO.md)保留已知缺口与验收方式。

## 参考来源

本仓库的协作规范继承 e-dialect 组织级贡献说明的基本原则：尊重开源许可证、认领 issue、使用清晰分支和 Conventional Commits、通过 PR 评审合并。旧仓库 `hinghwa-dict-web`、`hinghwa-dict-uni-app`、`hinghwa-dict-backend` 只作为迁移历史参考；新代码应以本仓库 `docs/` 和当前目录结构为准。
