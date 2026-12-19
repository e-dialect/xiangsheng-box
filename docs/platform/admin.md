# 管理后台工作台

管理首页由 Django admin 的 `app_list` 生成入口。该列表根据已注册模型的 admin 权限计算；工作台不自行枚举站点或拼接访问地址，因此没有权限的模块不会显示。地区角色权限仍由各自的 `ModelAdmin` 检查，工作台只改善导航和操作提示。

模板位于 `backend/guantou/templates/admin/`，本地样式位于 `backend/guantou/static/admin/hinghwa/admin.css`。页面没有外部 CDN 依赖，支持窄屏布局、键盘焦点提示、系统明暗偏好和减少动态效果。标题保持通用，不绑定某一地区品牌。

首页包含授权工作模块卡片和简短的操作指引。模块列表链接只在 Django admin 提供对应 `admin_url` 或 `add_url` 时渲染。没有可访问模块时显示联系管理员的提示。

[现有测评项目](../stations/pxm/migration.md#pending)的证书签发与撤销使用 `exams.admin.IssueForm` 和原 admin 权限校验。Django admin 的端到端表单测试覆盖新增确认、撤销理由、状态写入和地区授权过滤：

```sh
cd backend/guantou
ENV_FILE=/dev/null SQLITE_PATH=/tmp/station-admin-check.sqlite3 .venv/bin/python manage.py test config.test_admin_station
```

<a id="signals"></a>
## 乡音反馈分歧

从管理首页或网页版整理工作台打开“乡音反馈分歧”。有后台复核权限的整理员可以在工作台看到自己范围内的待核对数量，点击后进入同一份后台队列。后台会话过期时需要重新登录。待核对页只列出当前授权范围内有明显分歧的词条和口音组合。每组可听对应的公开录音，按用户自选的口音比较人数。这里不展示账户名单、采录地址或个人坐标。核对权限与普通录音地点查阅权相互独立。

- **按子片核对** 将这组标为待细查。先看各口音的汇总，再结合独立材料判断，避免把本人选择的口音当成采录地址。
- **本地有并存读法** 可向读者显示并存提示，不自动创建新的标准读音。
- **待补真人录音** 暂停通行提示，等待更多材料。用户可自主选择补录。
- **不采用本组反馈** 隐藏本组提示，保留处理记录。误操作可在“已处理”中撤销。

[统计与公开规则](../../backend/guantou/guantou/usage_signals.py)集中定义最低人数和分歧比例。词条按口音范围和不同的有效账号统计，具体录音另算。一个账号在不同录音上同时表达赞同与异议时，词条汇总只计入异议。账号停用、主方言变化、关联被替代或资料停止公开时重新判断资格。反馈不改词典主记录，不加积分。

[后台处理](../../backend/guantou/guantou/admin_usage_signals.py)每次只提交当前一组，并核对授权、处理状态和当前有效的逐条反馈。同一人在两段录音上留下相同反馈后撤回其中一条，即使总人数没变，也要重新核对。录音停止公开、主口音改变或他人已处理时，旧表单同样不能覆盖当前结果。处理结果和审核日志一起保存。若需正式修改词典，仍按[整理和审核](curation.md)执行。测试入口是 [test_usage_signals.py](../../backend/guantou/guantou/test_usage_signals.py)。
