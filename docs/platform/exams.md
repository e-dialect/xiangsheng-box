# 水平自测、公开报告与证书

页面和交互可以复用。目前服务端的题库、答卷和证书校验仍对应一个既有测评项目，详见[莆仙话数据归属](../stations/pxm/migration.md#pending)。其他地区不能靠替换标题或 AppID 开设自己的考试。

| 页面 | 接口 | 访问与分享 |
| --- | --- | --- |
| `/pages/exams/index` | `POST /exams/start/`、`resume/`、`submit/` | 免登录自测，按[服务端规则](../../backend/guantou/exams/views.py)组卷和计分。凭据和未完成答案只在本机恢复 |
| `/pages/exams/report?id=<share_id>` | `POST /exams/share/`、`GET /exams/reports/<share_id>/` | 交卷后主动生成公开报告，可撤回。报告只含成绩、等级和题数 |
| `/pages/exams/certificate?id=<number>` | `GET /exams/certificates/<number>/` | 按编号查验，访客看脱敏内容。持有人或有权签发者登录后可见完整字段，网页可打印 |

自测不签发正式证书。答题 token 只随续答、交卷和分享设置请求发送，不写入分享卡、URL 或公开报告。证书必须由有权人员在 Django 后台签发。现有证书编号见[分站说明](../stations/pxm/README.md)，排查签发与访问见[测评模块](../../backend/guantou/exams/README.md)。

[前端服务](../../frontend/src/services/exams.js) · [服务端校验](../../backend/guantou/exams/views.py) · [签发和撤销](../../backend/guantou/exams/admin.py) · [路由测试](../../frontend/tests/unit/examsService.test.js)
