# 部署说明

开发栈可从普通 Compose 或本地域名 Compose 启动。公网镜像的配置和恢复边界见[生产镜像](images.md)。

## 开发 Compose

首次启动时从示例创建根目录 `.env`。

```bash
test -f .env || cp .env.example .env
docker compose up --build
```

H5 与 Django 的宿主机端口分别由 `FRONTEND_PORT`、`BACKEND_PORT` 配置。默认值见 [.env.example](../../.env.example)，运行中的映射用 `docker compose ps` 查看。调整 API 地址时同时设置 `FRONTEND_BACKEND_URL`，它是浏览器可访问的地址。后端数据默认在宿主机 `data/backend/`，容器内挂载为 `/data`。启动入口执行数据库迁移，并尝试维护产品事件数据。

[本地域名配置](../../docker-compose.traefik.yml)使用 Traefik 按 Host 将 `guantou.localhost` 指向 H5，将 `api.guantou.localhost` 指向 Django。启动命令为 `docker compose -f docker-compose.traefik.yml up --build`。入口端口由 `TRAEFIK_PORT` 设置，H5 API URL 由 `TRAEFIK_FRONTEND_BACKEND_URL` 设置。前端 Nginx 提供静态文件和 H5 history fallback，开发版的 API 直接由浏览器请求。

公开资料目录和外部地图按[后端材料文档](../../backend/guantou/PUBLIC_MATERIALS.md)配置。启动前为容器增加相应挂载，并使进程具有必要读取权限。服务端密钥和私有数据由部署环境保管。

<a id="wechat-login"></a>
## 微信跨端登录

网页和原生 App 的跨端确认使用小程序 `pages/login/wechat-confirm`。手机网页与 App 使用 URL Link，电脑网页可显示小程序码。小程序与 API 的 AppID、请求域名配置和确认页版本应匹配。

1. 先部署后端登录请求表及确认接口，再发布含确认页的小程序。在待验环境确认可生成链接或小程序码，构建产物访问同一 API。
2. 保留独立的 `WECHAT_BRIDGE_WEB_ENABLED`、`WECHAT_BRIDGE_APP_ENABLED`。默认均关闭。默认确认目标为 `release`，受控测试环境才允许改用 `trial` 或 `develop`。
3. 单独验收已绑定账号、首次验证并绑定、创建账号、冲突、取消、过期和重试。核对切回发起端后仍是同一账号，原任务可继续。真机和签名安装包的验收结果应单独保存。
4. 回退某个入口时关闭相应开关。保留已绑定账号和已有数据。

## 静态 H5 发布

[手动 COS 工作流](../../.github/workflows/deploy-cos.yml)从指定源码构建 H5 并上传静态产物。输入 `target_prefix` 决定站点静态挂载路径，`backend_url` 决定浏览器访问的 API。工作流在仓库 Secrets 读取对象存储凭证及桶、区域配置。执行前检查目标前缀和 API 的来源允许配置。普通 CI、生产 OCI 镜像以及这个手动发布入口各有独立的触发条件。
