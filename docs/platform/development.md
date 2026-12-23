# 开发指南

后端位于 `backend/guantou`，前端位于 `frontend`。Python 和 Node 版本分别在 [.python-version](../../.python-version) 和 [.nvmrc](../../.nvmrc) 固定。前端依赖使用 Yarn 安装。Docker Compose 适合启动完整开发栈，开发端口和镜像入口见[部署说明](deployment.md)。

## 安装和启动

在仓库根目录执行 `make setup`，创建后端虚拟环境并按锁文件安装前端依赖。以下命令在 `backend/guantou` 运行。

```bash
source .venv/bin/activate
python manage.py migrate
python manage.py runserver
```

首次使用 Django 管理后台时，在目标开发库运行 `python manage.py createsuperuser`，然后访问本地后端的 `/admin/`。测试用户位于测试数据库。基础方言目录由迁移初始化，运营数据和可选材料按[后端材料文档](../../backend/guantou/PUBLIC_MATERIALS.md)另行配置。

H5 开发命令在 `frontend` 运行。

```bash
yarn dev:h5
```

浏览器使用终端显示的开发地址。API 默认地址见 [前端配置](../../frontend/src/const/urls.js)。API 使用其他开发端口时，启动前配置 `VITE_BACKEND_URL`。如果从零安装依赖，可在前端运行 `yarn install --frozen-lockfile --production=false`，后端依赖列表为 `backend/guantou/requirements.txt`。

## 音频和开发登录

上传音频时，后端使用 `ffmpeg` 和 `ffprobe` 规范化和验证音频。安装这两个程序后，在后端运行 `python manage.py probe_audio`。普通迁移和启动不主动探测。上传遇到能力缺失时会返回 503。Dockerfile 在构建中检查两个程序。

H5 手机验证码按钮默认隐藏。`VITE_PHONE_CODE_LOGIN_ENABLED` 是构建开关。本地演示需显式设置 `PHONE_CODE_DEMO_MODE=true`，仅限隔离环境与虚构号码。真实短信请按[验证码部署说明](sms.md)配置。公网服务和验收环境使用实际已配置的登录方式。

## 修改入口

应用按领域维护。词条、录音和整理流程经 Entry / Recording 服务进入。方言树、方言圈和账号使用相应服务模块。参见[后端开发指南](backend.md)和[前端开发指南](frontend.md)。

- 新请求使用统一 HTTP 内核与反馈服务。鉴权、静默和游客标识语义见[身份与审计](auth.md)。
- 客户端开关与统计事件见[能力矩阵和产品分析](capabilities.md)。
- 可选离线材料工具在 [tools/materials](../../tools/materials/README.md)。运行配置和外部材料由操作者提供。
- 提交前按[测试说明](testing.md)选择本地和 CI 验证。
