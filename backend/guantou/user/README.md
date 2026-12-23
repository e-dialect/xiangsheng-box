# 账户与登录

从[账户路由](urls/__init__.py)开始。`/users` 处理用户查找与注册，`/login` 处理密码登录与令牌刷新，具体实现在 [views.py](views.py)。带子路径的接口分为以下几类。

| 场景 | 查找顺序 |
| --- | --- |
| 验证码、找回密码、用户资料和绑定 | [共享路径](urls/accounts.py)同时挂在 `/users/` 与 `/login/`。验证码查 [verification.py](verification.py)，资料修改查 [view/manage.py](view/manage.py) |
| 小程序登录、网页微信登录与账号绑定 | [wechat.py](view/wechat.py)处理微信身份与已有账号的关联。涉及迁入身份时再看 [preview_wechat.py](preview_wechat.py) |
| 跨端微信确认 | [专用路径](urls/login.py)将不同确认动作交给 [wechat_bridge.py](view/wechat_bridge.py)。按 `start`、`confirm`、`exchange` 追踪发起、确认和兑换，取消与过期见[流程用例](test_wechat_bridge.py) |
| 密码通过后其他接口仍拒绝请求 | [tokens.py](tokens.py)负责签发和解析令牌，DRF 接入点在 [authentication.py](../guantou/authentication.py)。展示昵称与可搜索身份要看 [public_identity.py](public_identity.py) |

## 迁入身份

本地密码验证失败后，[旧凭据适配](view/hinghwa_login.py)会检查回退条件。遇到重名时查[迁入索引](preview_login_index.py)和[档案映射](preview_identity_projection.py)，核对来源编号与目标用户。禁止仅凭用户名转移登录权或后台角色。

[平台身份规则](../../../docs/platform/auth.md) · [尚待拆分的历史适配](../../../docs/stations/pxm/migration.md#pending) · [返回后端应用地图](../README.md)

### 旧身份与占位档案

登录核对身份台账、目标账号和原站返回的编号。机构资料编号不可登录。旧资料台账中的匿名占位编号可能与个人身份台账中的编号相同。只在已核对锁定的占位映射且目标账号不同的情况下，允许该个人继续原有验证。管理员仍须有有效签名和当前授权。普通用户名索引只负责路由，升级后如涉及同编号的普通用户，需用已核准的身份投影重建索引。
