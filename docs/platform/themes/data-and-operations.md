# 主题数据、权限与运营

[返回主题与装扮](README.md) · [实现与验证](architecture.md)

<a id="api"></a>

## API 与数据

字段以[模型](../../../backend/guantou/themes/models.py)、[序列化器](../../../backend/guantou/themes/serializers.py)、[路由](../../../backend/guantou/themes/urls.py)和前端 [themeSchema.js](../../../frontend/src/services/themeSchema.js)为准。

| 方法与路由 | 数据与权限 |
| --- | --- |
| `GET /themes/`、`GET /decorations/` | 公开分页目录，有 `catalog_version`。列表携带素材引用和状态，样式在各自的 `/<id>/` 详情读取 |
| `GET`、`PUT /users/theme/config/` | 当前账号的 `global_theme_id`、`decoration_map`、`is_cover_local_decoration`、`recent_use_list` |
| `POST /users/theme/apply/` | 启用指定 `item_type` 和 `item_id`，附 `platform`。成功后返回新的账号配置 |
| `GET`、`POST /users/theme/collects/` | 当前账号的收藏。删除使用 `DELETE /users/theme/collects/<item_id>/?item_type=theme`，局部装扮用 `item_type=decoration` |
| `GET`、`POST /users/theme/mixes/` | 保存当前账号的搭配，上限由[服务端](../../../backend/guantou/themes/services.py)定义。对 `/users/theme/mixes/<mix_id>/` 用 `PATCH` 改名、`DELETE` 删除 |
| `GET`、`POST /users/theme/entitlement/` | 已登录用户查询权益和领取符合条件的活动或创作者装扮 |
| `POST /users/theme/events/` | 允许游客记录主题事件。归属、限流和热度计数由服务端处理 |

项目类型为 `theme` 和 `decoration`，目录状态为 `available`、`coming` 和 `deprecated`，端为 `h5` 和 `miniprogram`。局部装扮通过 `component_type` 对应配置中的部件键。搭配中的 `decoration_ids` 由服务端依据已校验的 `decoration_map` 生成，覆盖开关参与搭配去重。

本地服务完成迁移后，将 `API_ORIGIN` 设为[本机后端地址](../deployment.md)，末尾不带斜杠。用只读请求核对公开目录和单件样式响应。

```bash
curl "$API_ORIGIN/themes/?status=available&privilege_type=free&sort=newest"
curl "$API_ORIGIN/themes/default/"
```

<a id="authorization"></a>

## 写入与权益校验

账号配置、启用、收藏、搭配、权益使用当前请求身份，个人记录按账号查询和写入。跨账号的搭配 ID 返回 404。客户端只提交配置或操作字段，应用样式来自目录，客户端提交的样式、计数、会员标记不进入配置。

| 权益 | 服务端启用条件 |
| --- | --- |
| `free` | 状态和目标端支持 |
| `member` | 状态和目标端支持，并且账号权益记录已是会员 |
| `activity` | 项目开放、当前在活动时间内、账号已领取且目标端支持 |
| `creator` | 状态和目标端支持、账号的创作者资格已开通且已领取项目 |

[服务端校验](../../../backend/guantou/themes/services.py)区分启用和同步。显式启用会拒绝状态、权限或端不符的项目。同步会清理无效映射，并可保留账号既有、当前端或当前资格下无法新启用的部件，供别的端或恢复资格后使用。保存搭配也不代表其中各项具备启用资格。公开目录和详情允许浏览项目介绍与预览素材，约束发生在账号权益与配置操作。

接口可返回 `data.reason`，例如 403 的 `privilege`、`terminal`，409 的 `coming`、`deprecated`、`mix_cap`、`mix_dup`，或 429 的 `rate`。启用、配置、收藏、搭配和事件各自的限流见[服务实现](../../../backend/guantou/themes/services.py)。收藏取消与添加共享写入额度。

<a id="operations"></a>

## Django 管理后台

由具备模型权限的 staff 在 [Django Admin](../../../backend/guantou/themes/admin.py)维护全局主题、局部装扮和权益。运行维护时使用合成账号复核携带的引用和相应权限。

- 保存目录时校验名称、样式 JSON、标签字典、终端与活动时间窗，并递增目录版本。活动时间需要成对提供，结束必须晚于开始。导航栏和底部 Tab 栏的局部装扮只能配置 H5。
- 有收藏、当前配置或搭配引用的目录项保留历史，使用 `deprecated` 表示下架。单项物理删除仅允许超级管理员删除无引用的 `coming` 草稿。
- 用户配置、收藏和搭配在后台供只读检查。主题和装扮的目录变更接入 [ObjectChangeLog](../../../backend/guantou/audit/signals.py)，单独的热度计数更新排除在对象变更审计之外。
- `python manage.py sync_theme_activity_windows` 按当前时间校正活动项状态。有变化时更新目录版本。此命令会写库，应在明确目标环境后运行。

<a id="telemetry"></a>

## 事件与数据治理

[themeAnalytics.js](../../../frontend/src/services/themeAnalytics.js)定义两端共用的事件和字段，覆盖进入、浏览、筛选、预览、启用、收藏、分享和必要的性能采样。前端仅过滤列举的顶层身份字段，并保留有上限的本地队列。自定义事件参数应使用项目标识和枚举值，避免附带用户令牌、联系方式、备注或原始资料。搜索词可能包含用户输入，检查或导出事件时限制在完成分析所需的范围。

主题事件 API 接收事件名和项目 ID，服务端按登录账号或访客标识保存和去重。这些数据具有可关联性。分享计数按事件、项目和身份在[服务端计数窗口](../../../backend/guantou/themes/services.py)内去重，客户端不直接设定计数。评估热度时区分浏览、收藏、分享和实际启用。

<a id="backend-tests"></a>

## 后端复核

在 `backend/guantou` 运行 `python manage.py test themes`。用例覆盖公开目录和版本、账号写入权限、活动和创作者领取、终端限制、跨账号隔离、下架历史、计数去重、限流、活动时间窗与目录删除校验。入口断言见 [themes/tests.py](../../../backend/guantou/themes/tests.py)。
