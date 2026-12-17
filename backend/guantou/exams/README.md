# 答卷、公开报告和证书

[测评路由](urls.py)中的凭据用途不同。遇到链接失效或登录后字段不全，从 [views.py](views.py) 对应函数查起。

| 手里有什么 | 检查哪里 |
| --- | --- |
| 答题凭据 `token` | `current` 按摘要找到答卷并检查有效性。续答和交卷在请求体中传凭据，避免进入 URL 或分享内容 |
| 分享标识 `share_id` | `share` 控制公开和撤回，`report` 查找已分享的成绩。关闭自测期间仍要允许撤回分享 |
| 证书编号 `number` | `certificate` 核对范围与撤销状态。公开结果隐藏个人信息，持有人和拥有相应签发权限的账户可查看完整字段 |

[模型](models.py)分别保存答卷和证书。自测交卷只生成成绩，正式签发与撤销由 [CertificateAdmin](admin.py) 处理。排查签发归属时还要看 `exam_region` 和[地区角色](../siteconfig/stations.py)。

[测评用例](tests.py) · [公开与分享规则](../../../docs/platform/exams.md) · [跨方言接入前的待办](../../../docs/stations/pxm/migration.md#pending) · [返回后端应用地图](../README.md)
