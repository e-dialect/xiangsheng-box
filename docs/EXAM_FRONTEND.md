# 莆仙话自测与证书页面

前端自测页通过 `/exams/start/`、`resume/` 和 `submit/` 完成答题；每题 5 分，共 20 题。token 只保存在当前设备本地，并只随恢复、交卷、分享设置请求发送，不写入 URL、分享文本或公开成绩页。设备本地保存未完成答案，交卷后可以撤回公开成绩链接。

公开成绩路由 `/pages/exams/report?id=<share_id>` 只读取成绩、等级、答对题数和总题数。分享必须由用户在成绩页主动生成；撤回后原链接立即无法读取。正式 PLPT 证书使用 `/pages/exams/certificate?id=<certificate_id>` 查验；编号接受旧格式 `PLPT` 加 10 位十进制数，也接受新格式 `PLPT` 加 20 位十六进制数，公开访客只看到脱敏姓名和证书状态；本人或签发员登录后还会看到证书完整字段。H5 支持打印或保存为 PDF。

旧 PXM `/PuxianExam`、`/Quiz`、`/pages/quizzes/...` 引导至新的自测入口；旧 `/users/certificate/<id>` 和 `/pages/users/certificate/<id>` 转到证书查验页。旧答题记录没有对应的新 attempt 或正式证书时不伪造迁移结果。

验证入口：

```sh
cd frontend
yarn test:unit tests/unit/examsService.test.js tests/unit/NotFoundPage.test.js
```
