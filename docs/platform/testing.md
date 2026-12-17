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

## 容器与发布

```bash
make docker-check
docker compose -f docker-compose.traefik.yml config
```

CI 另用隔离容器检查生产模式。精确镜像对、运行回执和发布条件见[生产镜像](images.md)。本地开发栈的成功启动只覆盖开发配置。

## H5 性能采样

从 `frontend` 执行 `node scripts/measure-h5-performance.mjs`。CI 中只在旅程分片保留性能报告，采样失败不会改变分片测试结果。比较多个版本时固定浏览器、构建产物、视口、数据和网络条件，记录样本量与范围。

用 `PERF_SEARCH_TERM` 固定检索词，用 `PERF_ENTRY_ID` 选择公开词条，环境有可播放录音时可用 `PERF_EXPECT_AUDIO=1` 记录播放。录音提交采样需要隔离账号的 `PERF_STORAGE_STATE` 和合成音频 `PERF_UPLOAD_FILE`，会写入目标数据库。凭据和含身份的 storage state 保存在版本库外。需要比较不同产物目录时使用 `PERF_H5_DIST` 和 `PERF_MP_WEIXIN_DIST`。
