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

## 资源权限

[V2ResourcePermission](../../backend/guantou/guantou/v2_permissions.py)允许读取端点已授权公开的内容。具体查询与序列化负责限制可见数据。写入先验证账号，再按资源、归属和整理员有效授权检查。词条整理权限与地区整理权限范围不同。临时授权到期或撤销后不再提供相应能力。特殊 action 应声明自身权限，并校验目标对象、站点范围与需要的业务状态。

## 访问与对象审计

[访问中间件](../../backend/guantou/audit/middleware.py)接受有效的 `X-Visitor-ID` UUID，缺失或无效时产生新标识。浏览器可复用响应中的访客 ID。游客记录含标识、用户代理和使用站点密钥生成的 IP 散列。访问事件含方法、路径（无 query string）、状态、请求 ID、耗时，以及可用时的账号关联。后台、静态资源、OPTIONS、能力接口、产品事件和微信跨端登录请求等路径跳过这类访问追踪。访问日志写入失败不改变业务响应。

[对象审计](../../backend/guantou/audit/signals.py)跟踪已登记业务模型的创建、修改和删除，记录对象、变化字段、前后快照及可用的操作者、访客和请求 ID。批量 `QuerySet.update()` 不触发实例保存信号，需要通用审计的写操作使用实例保存。整理流程通过 `CurationAction` 另保留业务理由、依据和授权快照。

审计数据可能关联账号或含业务快照，按授权查阅，避免复制到公开日志、工单或测试夹具。新日志保留诊断所需字段，排除令牌、请求体、明文 IP 与设备位置。一般产品事件的身份隔离见[能力矩阵和产品分析](capabilities.md)。主题事件使用[单独的计数与归属规则](themes/data-and-operations.md#telemetry)。

## 验证

测试公开读、未登录写、已登录越权、授权过期和正常操作。对审计相关变更核对跳过路径、敏感字段和写入失败时的业务响应。运行 `make backend-check`、`make frontend-check` 与 `make api-contract-check`，或先执行对应模块的定向用例。
