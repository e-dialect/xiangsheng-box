# 生产镜像

## 验收和发布

[CI](../../.github/workflows/ci.yml)分别检查开发 Compose、H5 E2E、前端构建和后端。生产运行检查由 [check-production-runtime.py](../../scripts/check-production-runtime.py)使用合成配置、临时数据、无外网、只读根文件系统及非特权用户启动候选镜像。运行回执说明这对镜像在该环境经过哪些检查。邮件、微信、对象存储和备份恢复需按目标环境另验。

[发布工作流](../../.github/workflows/release.yml)仅在配置的受信任仓库运行。它核验当前 `main` 的完整提交 SHA、对应且最新的成功 CI、以及 `CI gate` 成功后才允许发布。验收的精确镜像对为 `linux/amd64`，发布产物含 `release-manifest.json` 和运行回执。重复发布会验证并复用已经存在的提交镜像。部署时按清单固定镜像的 manifest digest，复核 config digest 和源码修订。

## 运行配置

| 组件 | 上线前核对 |
| --- | --- |
| Django | `ENVIRONMENT=production`。入口选择 `config.production`、执行迁移，再依 [容器启动脚本](../../backend/guantou/docker/entrypoint.sh)启动 Gunicorn。显式使用非 root UID，挂载可写 `/data` 和 `/tmp`。持久化 SQLite 和本地媒体，生产日志写入标准输出与标准错误 |
| H5 | Nginx 的 UID、GID 和端口见 [前端 Dockerfile](../../frontend/Dockerfile)。提供可写 `/tmp`。发布镜像以空的 `VITE_BACKEND_URL` 构建，浏览器同源访问 API。开发版镜像的运行时 URL 替换会写入静态产物 |
| 入口网关 | 根据公开 API 根路径与 `/static/` 转发 Django，H5 路径转发前端。可信网关注入 `X-Forwarded-Proto`，后端保持在网关之后 |
| 应用设置 | 按 [生产设置](../../backend/guantou/config/production.py)提供各自独立的 `SECRET_KEY`、`JWT_KEY`，HTTPS 的 `PUBLIC_BACKEND_URL`，以及启动校验要求的邮件、小程序与存储配置。关闭 `DEBUG` 及手机、邮件和微信绑定的 demo 开关 |
| 对象存储 | 配置独立的 `COS_KEY_PREFIX`。常规上传/删除按此前缀处理。前缀之外的权限由存储侧策略控制。启用私有媒体管理时检查其独立存储配置。远端对象需独立纳入备份 |

`/site-settings/capabilities` 可用于本机 readiness。生产设置为该路径豁免 HTTPS 重定向，并照常校验 Host。接口可达与账号登录、业务数据授权、外部投递和恢复过程是不同的验收项。

生产 H5 镜像的 `VITE_PHONE_CODE_LOGIN_ENABLED` 固定为 `false`，发布清单记录该构建值。当前后端在关闭短信 demo 时返回 503。接入真实投递后，应先验证投递链，再修改构建参数及清单契约并重新发布。该入口受构建参数控制。

## 迁移和恢复

清单中的迁移摘要标识该镜像的 Django 迁移源码。首次部署在隔离库验证全新迁移。升级前验证实际旧库的备份、迁移和恢复流程，使用隔离副本演练版本切换并保存结果。备份实体、密钥和运行配置由目标环境保管。SQLite、本地媒体及远端对象的恢复要分别验证，避免用历史备份覆盖活跃数据。
