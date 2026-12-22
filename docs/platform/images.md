# 生产镜像

## 验收和发布

[CI](../../.github/workflows/ci.yml)分别检查开发 Compose、H5 E2E、前端构建和后端。生产运行检查由 [check-production-runtime.py](../../scripts/check-production-runtime.py)使用合成配置、临时数据、无外网、只读根文件系统及非特权用户启动候选镜像。运行回执说明这对镜像在该环境经过哪些检查。邮件、微信、对象存储和备份恢复需按目标环境另验。

[发布工作流](../../.github/workflows/release.yml)仅在配置的受信任仓库运行。它核验当前 `main` 的完整提交 SHA、对应且最新的成功 CI、以及 `CI gate` 成功后才允许发布。验收的精确镜像对为 `linux/amd64`，发布产物含 `release-manifest.json` 和运行回执。重复发布会验证并复用已经存在的提交镜像。部署时按清单固定镜像的 manifest digest，复核 config digest 和源码修订。

## 运行配置

| 组件 | 上线前核对 |
| --- | --- |
| Django | `ENVIRONMENT=production`。入口选择 `config.production`、执行迁移，再依 [容器启动脚本](../../backend/guantou/docker/entrypoint.sh)启动 Gunicorn。显式使用非 root UID，挂载可写 `/data` 和 `/tmp`。持久化 SQLite 和本地媒体，生产日志写入标准输出与标准错误 |
| H5 | Nginx 的 UID、GID 和端口见 [前端 Dockerfile](../../frontend/Dockerfile)。提供可写 `/tmp`。发布镜像默认同源；运行时公开配置写到可写的 `/tmp`，不会改静态产物 |
| 入口网关 | 根据公开 API 根路径与 `/static/` 转发 Django，H5 路径转发前端。可信网关注入 `X-Forwarded-Proto`，后端保持在网关之后 |
| 应用设置 | 按 [生产设置](../../backend/guantou/config/production.py)提供各自独立的 `SECRET_KEY`、`JWT_KEY`，HTTPS 的 `PUBLIC_BACKEND_URL`，以及启动校验要求的邮件、小程序与存储配置。关闭 `DEBUG` 及手机、邮件和微信绑定的 demo 开关 |
| 对象存储 | 配置独立的 `COS_KEY_PREFIX`。常规上传/删除按此前缀处理。前缀之外的权限由存储侧策略控制。启用私有媒体管理时检查其独立存储配置。远端对象需独立纳入备份 |

`/site-settings/capabilities` 可用于本机 readiness。生产设置为该路径豁免 HTTPS 重定向，并照常校验 Host。接口可达与账号登录、业务数据授权、外部投递和恢复过程是不同的验收项。

生产 H5 镜像的 `VITE_PHONE_CODE_LOGIN_ENABLED` 固定为 `false`，发布清单记录该构建值。当前后端在关闭短信 demo 时返回 503。接入真实投递后，应先验证投递链，再修改构建参数及清单契约并重新发布。该入口受构建参数控制。

## 迁移和恢复

清单中的迁移摘要标识该镜像的 Django 迁移源码。首次部署在隔离库验证全新迁移。升级前验证实际旧库的备份、迁移和恢复流程，使用隔离副本演练版本切换并保存结果。备份实体、密钥和运行配置由目标环境保管。SQLite、本地媒体及远端对象的恢复要分别验证，避免用历史备份覆盖活跃数据。

### 离线卷演练

仅在隔离、断网的可信目录操作，使用合成数据或已获授权的冻结副本。示例假设 `/drill/old` 同时含有停写后取得的独立 `db.sqlite3` 和同一时点的 `media/`。有 WAL、SHM 或 journal 时，先由数据库负责人在停写窗口生成一致副本，勿手动删除伴随文件。运行期间禁止其他进程修改输入、输出或其父目录。使用无链接的绝对路径，输出目录必须尚不存在，升级演练要另预留三份卷和迁移临时空间。

在已核对提交的仓库根目录运行以下[脚本入口](../../scripts/ops/)。三个目标默认都使用 `backend/guantou/.venv/bin/python`。无仓库虚拟环境时可在每条命令中指定解释器，例如 `make backup PYTHON=python3.12 SOURCE=/drill/old TARGET=/drill/backup`。备份和恢复只需 Python 3.11 以上的标准库。升级需使用已安装对应后端依赖的 Python 3.12 环境。

```sh
make backup SOURCE=/drill/old TARGET=/drill/backup
# 独立保管上一步输出的 snapshot_sha256。恢复时将其值作为 SHA256 传入。
make restore SOURCE=/drill/backup TARGET=/drill/restored SHA256="<已保存的摘要>"
# 独立演练，自带一次新备份
make upgrade_with_rollback SOURCE=/drill/old TARGET=/drill/run
```

- 备份比对数据库与本地媒体逐文件 SHA-256，检查 SQLite 完整性、外键和迁移记录。恢复先核对清单摘要，再验证文件及恢复副本。清单含路径，按敏感数据保管。配置、密钥、远端 COS 对象及其历史版本需独立保护和验证。
- 升级只在 `run/candidate` 执行 Django 迁移，忽略部署环境文件。迁移失败、库检查失败或本地媒体变化时，从 `run/snapshot` 自动恢复到 `run/recovered`，即使恢复成功也返回失败。中断、空间不足或未收到恢复校验成功提示时，隔离残留目录，使用独立摘要向新目录重新恢复。
- 逐项复核用户、录音、媒体、授权与撤回状态。另用旧镜像在兼容副本演练只读代码回退，记录新旧 SHA、镜像 digest、迁移、配置版本、停写点、备份摘要和验收人。恢复会漏掉停写点之后的新投稿及撤回，须保全新增记录并核对差异后才可重新开放。脚本不切换服务、不重灌 Demo 库，生产操作仍须 R2 人工验收。

### H5 多站点运行时配置

同一个 H5 镜像摘要可分别部署到不同域名。入口反向代理决定网页域名，容器环境变量 `H5_STATION`（目录中的地区 ID，可留空）选择地区；`VITE_BACKEND_URL`（可选）指定浏览器访问的环境专属 HTTPS API origin。不填 API origin 时保持默认同源模式，由各部署自己的入口将 API 路径交给现有后端。仅本地开发可用 HTTP localhost。部署方应在各自的后端保留并验证精确 Host、CORS 和 CSRF 配置；前端设置不会改变后端授权。配置仅允许公开地区 ID 和 API origin，不能放密钥。启动时生成的公开配置只写到 `/tmp`，浏览器不缓存，镜像中的 JS/CSS 保持只读。此路径不替换环境的 SQLite、媒体、路由或认证配置。

此机制不适用于独立 H5 ZIP（仍按地区导出合同验证）或微信小程序。小程序需要独立的构建产物、应用 ID、API 入口和微信公众号平台合法域名，不会加载 Nginx 启动配置。包含 `example.invalid` 的测试导出只能作占位或功能验证，不能当作线上成品。
