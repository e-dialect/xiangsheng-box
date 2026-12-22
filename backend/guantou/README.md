# 后端应用地图

这里是 Django 工程目录。[manage.py](manage.py) 是运行管理命令的入口，同名子目录 `guantou/` 保存词条、录音和整理业务。已知请求地址时，先查[路由总表](../../docs/platform/routes.md#api)，再看 [config/urls.py](config/urls.py) 的挂载顺序。

## 从问题找到代码

| 想查什么 | 从哪里看 |
| --- | --- |
| 某个站点有哪些入口，某个地区能否投稿 | [站点配置](siteconfig/README.md)负责请求范围、开关和展示配置，[资料可用性](lexicon/capabilities.py)检查当前方言能提供的内容 |
| 词条、录音、评论、收藏和整理队列 | [主资源路由](guantou/urls/README.md)定位视图和权限，[核心模型](guantou/models.py)记录对象之间的关系 |
| 同一写法的各地读音、概念和辞书来源 | [辞书与图谱](lexicon/README.md)说明查询、署名、候选导出与复核 |
| 本地语料异写候选报告 | [挖掘与复核命令](guantou/ORTHOGRAPHY_MINING.md)说明快照输入、报告与复核流程 |
| 投稿人身份、微信确认与登录凭据 | [账户](user/README.md)追踪登录和绑定，[访问审计](audit/middleware.py)记录请求活动 |
| 上传成功却无法播放、需要恢复误隔离的文件 | [文件](files/README.md)沿媒体引用查访问条件和存储 |
| 拼音、亲属称谓、练习题与合成试读 | [地方工具](localtools/README.md)查资料发布与口音覆盖 |
| 文章、纠错、历史互动、奖励与听音找字 | [社区与历史资料](heritage/README.md)查业务归属和检索入口 |
| 续答、分享报告、查验证书 | [测评](exams/README.md)区分答卷和签发记录 |

其他独立入口包括[公告](announcements/urls.py)、[通知](inbox/urls.py)、[用户装扮](themes/urls.py)和[产品事件](productanalytics/urls.py)。管理工作台从 [admin_workbench.py](guantou/admin_workbench.py) 查起。

## 动手前

- 本地启动按[开发指南](../../docs/platform/development.md)配置。在本目录运行 `python manage.py help` 查可用命令，运行 `python manage.py check` 检查配置。改完接口再按[验证指南](../../docs/platform/testing.md)核对契约。
- 接入地区资料先读[外部资料说明](PUBLIC_MATERIALS.md)。排查空结果时，先确认站点范围、资料是否已发布和当前请求是否有权访问。
- 新增方言前先看[仍与莆仙话资料绑定的功能](../../docs/stations/pxm/migration.md#pending)。通用规则见[平台后端指南](../../docs/platform/backend.md)，其他已知缺口见[待办](../../docs/TODO.md)。
