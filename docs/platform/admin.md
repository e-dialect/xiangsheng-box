# 管理后台工作台

管理首页由 Django admin 的 `app_list` 生成入口。该列表根据已注册模型的 admin 权限计算；工作台不自行枚举站点或拼接访问地址，因此没有权限的模块不会显示。地区角色权限仍由各自的 `ModelAdmin` 检查，工作台只改善导航和操作提示。

模板位于 `backend/guantou/templates/admin/`，本地样式位于 `backend/guantou/static/admin/hinghwa/admin.css`。页面没有外部 CDN 依赖，支持窄屏布局、键盘焦点提示、系统明暗偏好和减少动态效果。标题保持通用，不绑定某一地区品牌。

首页包含授权工作模块卡片和简短的操作指引。模块列表链接只在 Django admin 提供对应 `admin_url` 或 `add_url` 时渲染。没有可访问模块时显示联系管理员的提示。

[现有测评项目](../stations/pxm/migration.md#pending)的证书签发与撤销使用 `exams.admin.IssueForm` 和原 admin 权限校验。Django admin 的端到端表单测试覆盖新增确认、撤销理由、状态写入和地区授权过滤：

```sh
cd backend/guantou
ENV_FILE=/dev/null SQLITE_PATH=/tmp/station-admin-check.sqlite3 .venv/bin/python manage.py test config.test_admin_station
```
