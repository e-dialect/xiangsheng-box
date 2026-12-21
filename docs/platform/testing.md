# 测试说明

按[开发指南](development.md)准备本地依赖。根目录 `make check` 汇总后端、前端、材料工具、API 契约、提交信息和 Docker 检查。浏览器用例单独运行。

## 后端与契约

```bash
make backend-check
make materials-check
make api-contract-check
```

`backend-check` 执行 Django 系统检查、迁移漂移检查、应用测试和 Black。具体测试模块与 [Makefile](../../Makefile) 和 [CI](../../.github/workflows/ci.yml) 保持一致。只验证一个应用时，可在 `backend/guantou` 的虚拟环境运行 `python manage.py test <应用名>`。材料工具用 `unittest` 执行可独立运行的测试，API 检查同时核对实现和 [OpenAPI](../api/v1/openapi.yaml)。

## 前端与 H5 E2E

在前端目录运行 `yarn lint`、`yarn test:unit`。和 CI 一致的双端构建见[构建告警门禁](build-warnings.md)。从仓库根目录启动默认开发栈，再进入前端目录运行测试。

```bash
docker compose up -d --build
cd frontend
yarn playwright install chromium
yarn wait:e2e:h5
yarn test:e2e:h5
```

Playwright 默认地址见 [playwright.config.js](../../frontend/playwright.config.js)。等待脚本检查 H5、后端轮播配置和录音 API。非默认服务用 `E2E_BASE_URL` 指向 H5。直接请求后端的 smoke 用例使用 `E2E_BACKEND_URL`，共享视觉夹具使用 `VISUAL_REVIEW_API_ORIGIN`。个别用例直接匹配默认的本地 API，修改端口时应核对该用例的请求匹配。

可用 `yarn test:e2e:h5 tests/e2e/v2-visual-regression.spec.js --workers=1` 单独执行视觉巡检。CI 分开运行旅程用例和视觉巡检，并汇总结果。微信小程序交互在开发者工具或目标设备检查。

### H5 CI 失败定性

从失败分片下载 `h5-evidence-<分片>-<运行尝试>`。对照 `failedTests` 的 UTC 起始时间和毫秒时长，在 `backendEvents` 中查看同一时间窗的 HTTP 方法、状态码和 SQLite 锁日志。回到该分片的 Playwright 输出查看断言和定位器，再查看原有容器日志。HTTP 时间记录在服务端响应时；同一时间窗内也可能有健康检查、并发请求或未到达后端的浏览器请求，时间重叠只用于定位，需结合具体测试和错误确认归因。

- 跳过 Playwright 执行或报告未产生时，先查看启动和健康检查步骤。
- 有 SQLite 锁日志时，区分锁与当次断言是否关联。同一异常可在一次请求中打印多行，`sqliteLockLogLines` 计的是匹配行数。
- 截图或导航等待失败时，单独记录对应等待点。可见状态与断言期望不同则保留正常功能回归的证据。

开发栈默认写入 Django 的轮转日志。脚本将应用时间转换成 UTC，按事件类型优先读取应用日志，没有匹配时再读取 Compose 时间戳。若 `sources` 中 HTTP 来源为空，不能据此认定请求成功或断言没有锁。

诊断归档仅含时序元数据。它不复制 URL、请求和响应内容、错误正文、凭据或 Playwright 原始报告。诊断步骤独立于测试结果。评估 [#401](https://github.com/e-dialect/xiangsheng-box/issues/401) 时核对同一主线提交连续三次完整旅程和视觉分片，逐次核查测试结果及后端日志。

查词按钮视觉用例从首页主导航进入。失败时，`searchNavigation` 依次标出首屏、点击「查词条」、路由到达、搜索框可见的耗时和报错标记。结合最后出现的阶段排查 [#810](https://github.com/e-dialect/xiangsheng-box/issues/810)。会员身份恢复可能早于首页挂载。阶段缺失或同期出现锁日志都不足以单独判定原因。

## 容器与发布

```bash
make docker-check
docker compose -f docker-compose.traefik.yml config
```

CI 另用隔离容器检查生产模式。精确镜像对、运行回执和发布条件见[生产镜像](images.md)。本地开发栈的成功启动只覆盖开发配置。

## H5 性能采样

从 `frontend` 执行 `node scripts/measure-h5-performance.mjs`。CI 中只在旅程分片保留性能报告，采样失败不会改变分片测试结果。比较多个版本时固定浏览器、构建产物、视口、数据和网络条件，记录样本量与范围。

用 `PERF_SEARCH_TERM` 固定检索词，用 `PERF_ENTRY_ID` 选择公开词条，环境有可播放录音时可用 `PERF_EXPECT_AUDIO=1` 记录播放。录音提交采样需要隔离账号的 `PERF_STORAGE_STATE` 和合成音频 `PERF_UPLOAD_FILE`，会写入目标数据库。凭据和含身份的 storage state 保存在版本库外。需要比较不同产物目录时使用 `PERF_H5_DIST` 和 `PERF_MP_WEIXIN_DIST`。
