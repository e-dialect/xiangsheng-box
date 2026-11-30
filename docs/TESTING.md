# 测试说明

## 后端

```bash
cd backend/guantou
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test config guantou announcements user siteconfig files inbox audit themes
black --check announcements guantou user siteconfig files inbox audit utils config themes
```

当前主测试范围包括核心 `guantou` DRF API，以及公告、用户、站点配置、文件和通知边界。旧 Apifox JSON 集合不再作为新仓库验收入口。

## 前端

```bash
cd frontend
yarn lint
yarn test:unit
yarn build
yarn build:mp-weixin
```

前端单测使用 Vitest。当前重点覆盖请求兼容层，保证 `request` 与 `rawRequest` 的静默、跳登录和 token 语义不会被误改。H5 构建和 mp-weixin 构建都作为基础门槛。

## H5 E2E

```bash
docker compose up -d --build
cd frontend
yarn wait:e2e:h5
yarn test:e2e:h5
```

H5 E2E 使用 Playwright，默认访问 `http://localhost:8181`。普通 Docker Compose 下，`yarn wait:e2e:h5` 会等待 H5 首页、后端能力接口和 Recording API 都可访问，避免容器冷启动时前端 nginx 已启动但 Django 仍在迁移导致测试过早开始。测试覆盖“听 / 查 / 录 / 我”、受保护 API 的未登录行为和主要页面可达性。

Traefik 域名分流模式可以用下面的环境变量手测同一套 E2E：

```bash
E2E_BASE_URL=http://guantou.localhost E2E_BACKEND_URL=http://api.guantou.localhost yarn test:e2e:h5
```

## Docker

```bash
docker compose config
docker compose build backend frontend
docker compose -f docker-compose.traefik.yml config
```

根目录 compose 必须能直接构建后端和前端镜像。后端镜像使用 Python 3.12，容器启动时自动执行数据库迁移。

## 材料处理工具

```bash
./backend/guantou/.venv/bin/python -m unittest discover tools/materials/tests
```

只测试无副作用的通用和地域纯函数。`tools/materials/*/legacy/` 中的历史脚本不进入 CI，除非补齐 fixture、参数化输入输出和单独依赖。

## 根目录快捷命令

```bash
make backend-check
make frontend-check
make docker-check
make materials-check
make check
```

## 手动验收

- 录：只填录音、地区和大意即可提交；写法与音标可选。
- 查：同形异读异义返回不同 Entry，无录音词条显示待补音。
- 关联：同一 Recording 可关联 primary、mention 和 competing Entry。
- 方言树：可停在“莆仙方言”，也可继续到城里；普通页面不显示限定码。
- 用户资料：默认方言引用树节点、旧县镇资料可追溯，公开资料不泄露联系方式。
- 读音证据：PronunciationVariant 关联 Entry 与地区，EvidenceRecord 保留原文。
- 异常：字段错误直接映射 `data.<field>.code/message`，500 不返回原异常字符串。
- 治理：授权过期即失效，整理动作保留理由、前后快照和依据。
- 账户：收藏私有，贡献履历不显示积分等级或权威称号。

## H5 性能基线（#278）

启动普通 Docker Compose，安装前端依赖和 Chromium。在 frontend 目录运行：

```sh
yarn wait:e2e:h5
node scripts/measure-h5-performance.mjs
```

默认在同一个提交上串行采样三次。每次使用 390×844 的新 Chromium context、不限速，保留真实页面和接口。CI 的 H5 journeys 分片上传 h5-performance artifact，采样结果不参与通过判定。报告包含原始样本、页面时间点、FCP/LCP、CLS、长任务超出 50 ms 的累计时间、资源瀑布以及各指标的样本量、中位数和范围。绘制和布局指标截至该次旅程最后一个观察点。

默认采集首页、真实查词（允许零结果）和游客录音登录提示。用 `PERF_SEARCH_TERM` 选择固定搜索词，用 `PERF_ENTRY_ID` 指定固定的公开词条。测试站有可播放的录音时，设置 `PERF_EXPECT_AUDIO=1`，记录从按下播放按钮到浏览器触发 `playing` 的耗时。

首页分别记录页面标题可见、首批录音响应完成和列表或空态可见。接口或页面加载出错的轮次记入 `failures`。查词报告记录正式搜索请求中的实际查询词，支持页面规范化后的问句。

用 `PERF_STORAGE_STATE` 指定隔离测试账户的 Playwright storage state，可以采集录音表单。可再用 `PERF_UPLOAD_FILE` 指定一段合成音频，记录文件预览和提交后的跳转。上传场景会在表单中选择 `PERF_UPLOAD_DIALECT` 指定的地区，默认是莆田。这个选项会在目标数据库创建三条真实测试投稿，只用于隔离环境。storage state 含登录凭据，保存在忽略目录内。

报告也记录可用的 H5 和微信构建目录的总字节数和最大的十个文件。CI 从正在运行的容器读取 H5 产物。默认目录是 `dist/build/h5` 和 `dist/build/mp-weixin`，可用 `PERF_H5_DIST` 和 `PERF_MP_WEIXIN_DIST` 指定。跨域资源未提供 Timing-Allow-Origin 时，`transferBytes` 的 0 无法用于判断缓存命中。比较报告时固定构建、浏览器、网络和测试数据。
