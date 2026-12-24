# 身份、游客与审计

## 请求身份

统一请求内核为 [httpClient.js](../../frontend/src/utils/httpClient.js)。业务兼容层 `request` 默认提供错误提示和登录引导，`rawRequest` 默认静默并由调用方处理 401。登录、注册和其他公开请求应显式传 `auth: false`，避免把本机残留令牌带入该请求。需要账号权限的请求用 `Authorization: Bearer <token>`。

```js
import { request } from '@/utils/httpClient';

export function listPublicEntries(params) {
  return request('GET', '/entries/', params, { auth: false });
}
```

Django 的 DRF 资源使用 [BearerTokenAuthentication](../../backend/guantou/guantou/authentication.py)。旧式 Django view 使用 [get_request_user 或 check_request_user](../../backend/guantou/user/tokens.py)。客户端游客标识仅用于记录访问，账号权限以令牌和后端校验为准。

手机号登录的开关、密钥、发送与校验限制见[短信部署说明](sms.md)。

## 游客访问凭证与足迹认领

可证明的游客访问由 [audit/visits.py](../../backend/guantou/audit/visits.py) 与 [guestVisit.js](../../frontend/src/services/guestVisit.js) 协作管理，协议版本为 `visit-history-v1`：

- `POST /visitor-sessions/`（限流 `120/minute`、拒绝已登录态、响应 `no-store`）签发当前站点内 **30 天有效**的 `visitor_id` 与敏感凭证 `proof`；服务端仅保存 `proof` 的 SHA-256 `proof_hash`。
- 匿名请求通过 `X-Visitor-ID` 与 `X-Visitor-Proof` 请求头携带凭证（CORS 已放行 `x-visitor-proof`）。仅凭 `X-Visitor-ID` 不会向受保护访问追加事件，也不能完成认领。凭证不得写入公开链接、产品事件或日志。
- 登录或注册页通过 [VisitChoice.vue](../../frontend/src/components/login/VisitChoice.vue) 提供显式 opt-in 开关；仅在用户勾选并完成认证后，客户端才调用 `POST /visitor-sessions/claim/` 按站点原子认领（事务首条条件更新兼容 SQLite 并发保护），同时关联同 `visitor_id` 的未归属 `ThemeEventLog` 并在本机搬迁受限搜索词历史（不上传搜索词或录音草稿）。未关联 `GuestVisit` 的历史 `VisitorEvent` 不会随认领合并。
- `POST /visitor-sessions/end/` 结束未认领访问；`GET/POST /activity/me/` 供本人查看本站足迹（不返回原始路径与凭证）并解除关联；`POST /activity/` 仅接受白名单活动类型标记，不接收用户输入，也不作为产品分析证据。
- 与本地草稿会话（[guestDraftSession.js](../../frontend/src/services/guestDraftSession.js) 的 24 小时游客草稿桶）相互独立：登录时先执行 `detachVisitForLogin()` 保存待认领凭证与草稿桶范围，再结束草稿会话；401 或退出会发出 `guest-visit-ended` 清理当前未认领访问。

## 分用途录音授权

录音公开展示与可选用途分离，由 [audit/purposes.py](../../backend/guantou/audit/purposes.py) 与 `RecordingPurposeEvent` 不可变事件表记录（协议版本 `recording-purposes-v1`）：

- 环境变量 `RECORDING_OPTIONAL_PURPOSES` 默认 `[]`（默认关闭）。代码层仅允许 `research` 与 `training` 纳入可开放集合 `REVIEWABLE`；`commercial`、`derivatives`、`synthesis` 保持硬编码关闭，不能仅通过环境变量开启。
- 仅当录音具备受保护媒体、未撤回、已记录公开展示授权（`public-display-v1`）且发声人声明为本人（`speaker_consent_source == "self"`）时，投稿人才可修改可选用途；代录不能代替发声人授权其他用途。
- `POST /recordings/{recording_id}/purposes/` 按 `version` + `revision` 乐观锁更新（空数组表示全部拒绝或撤回）；`GET /recordings/{recording_id}/` 仅向投稿人返回 `purpose_receipt` 并附带 `Cache-Control: private, no-store`。投稿、重投与撤回均写入新快照。
- 后续可选用途处理前须调用 `require_recording_purpose()` 实时复核；说明、媒体、发声人来源或公开授权版本变更后标记 `needs_review` 并停用原选择。撤回或重投会阻止后续未获授权的处理，不承诺收回已公开传播的副本。

## 资源权限

[V2ResourcePermission](../../backend/guantou/guantou/v2_permissions.py)允许读取端点已授权公开的内容。具体查询与序列化负责限制可见数据。写入先验证账号，再按资源、归属和整理员有效授权检查。词条整理权限与地区整理权限范围不同。临时授权到期或撤销后不再提供相应能力。特殊 action 应声明自身权限，并校验目标对象、站点范围与需要的业务状态。

## 访问与对象审计

[访问中间件](../../backend/guantou/audit/middleware.py)接受有效的 `X-Visitor-ID` UUID，缺失或无效时产生新标识。浏览器可复用响应中的访客 ID。游客记录含标识、用户代理和使用站点密钥生成的 IP 散列。访问事件含方法、路径（无 query string）、状态、请求 ID、耗时，以及可用时的账号关联。后台、静态资源、OPTIONS、能力接口、产品事件和微信跨端登录请求等路径跳过这类访问追踪。访问日志写入失败不改变业务响应。

[对象审计](../../backend/guantou/audit/signals.py)跟踪已登记业务模型的创建、修改和删除，记录对象、变化字段、前后快照及可用的操作者、访客和请求 ID。批量 `QuerySet.update()` 不触发实例保存信号，需要通用审计的写操作使用实例保存。整理流程通过 `CurationAction` 另保留业务理由、依据和授权快照。

审计数据可能关联账号或含业务快照，按授权查阅，避免复制到公开日志、工单或测试夹具。新日志保留诊断所需字段，排除令牌、请求体、明文 IP 与设备位置。一般产品事件的身份隔离见[能力矩阵和产品分析](capabilities.md)。主题事件使用[单独的计数与归属规则](themes/data-and-operations.md#telemetry)。

## 验证

测试公开读、未登录写、已登录越权、授权过期和正常操作。对审计相关变更核对跳过路径、敏感字段和写入失败时的业务响应。运行 `make backend-check`、`make frontend-check` 与 `make api-contract-check`，或先执行对应模块的定向用例。
