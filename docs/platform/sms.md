# 手机登录与短信发送

## 配置和上线

默认不发送短信。保持 `PHONE_CODE_DEMO_MODE=false`，未完整启用供应商时，发送返回 503，校验也不会放行旧凭据。只有与真实账号数据隔离的本地环境可以显式打开演示模式，用虚构号码测试。生产配置拒绝演示开关，演示码和真实短信的校验记录也相互隔离。

1. 在腾讯云开通[国内短信 SendSms](https://cloud.tencent.com/document/api/382/55981)，审核签名和仅含一个六位验证码参数的登录模板。只授权独立服务账号发送所需短信，限制供应商侧每日费用和告警。签名填文字，模板和应用填编号。
2. 从后端密钥管理注入独立的 `SECRET_KEY`、`SMS_SECRET_ID`、`SMS_SECRET_KEY`、`SMS_APP_ID`、`SMS_SIGN_NAME`、`SMS_TEMPLATE_ID`。不得复用 COS 凭据、写入前端或提交环境文件。先备份和执行 `python manage.py migrate`，再设置 `SMS_ENABLED=true`。多进程须共享同一业务库和密钥。
3. 在隔离环境用获准测试号码确认送达、错误码、超时和一次性登录。核对供应商计费和服务日志后才用 `VITE_PHONE_CODE_LOGIN_ENABLED=true` 构建客户端。关闭后端开关即可停发并暂停验证。回退应用时仍保持演示关闭，保留新表，不恢复旧验证码。

## 限流与告警

单号默认冷却 60 秒。首个请求开始计时，24 小时内总请求上限 `SMS_DAY_LIMIT` 为 100，单号 `SMS_PHONE_DAY_LIMIT` 为 5。每小时 IP 上限 `SMS_IP_HOUR_LIMIT` 为 30，访客上限 `SMS_DEVICE_HOUR_LIMIT` 为 10。按请求预扣，不以送达数计费估算。访客标识可轮换，只作辅助，缺失时使用对端地址。默认只信任直连 IP。仅当反向代理覆盖客户端的 X-Real-IP 且隔绝直连时，才在 `SMS_TRUSTED_PROXY_IPS` 列出代理的确切地址（逗号分隔）。不读取任意转发链。

SDK 超时设为 5 秒。只接受唯一目标号码的成功回执，超时或拒绝返回 502，不自动重发，不覆盖上次仍有效的码。用户在冷却后可重新申请。默认有效期 300 秒，同一验证码最多尝试五次，成功只消费一次。应用只向提供方发送手机号、签名、模板与验证码等必要参数。验证码和限流主体在库中为带密钥的摘要，过期记录在后续申请时清理。账号手机号沿用现有身份表。访问审计见[身份与审计](auth.md)。

监控日志中的 `sms_delivery_failed`、`sms_reservation_superseded` 错误和 `sms_limited scope=budget` 告警，出现即核对配额与供应商状态。按时间聚合 `sms_accepted`、`sms_verification_failed`，排查异常增长。禁止记录验证码、请求体、原始号码和供应商异常详情。真实接收率仍需供应商回执核验。
