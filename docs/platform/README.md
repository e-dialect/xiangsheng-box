# 平台通用能力

从[文档首页](../README.md)进入这里可以查到所有站点共用的规则。具体站点当前开放哪些能力，取决于资料、客户端、地区开关和用户权限。

## 从任务找入口

| 任务 | 主要行为 | 参考 |
| --- | --- | --- |
| 听乡音 | 在方言圈听公开录音，切换同级声音、文章和集盒 | [产品设计](product.md) · [声音与地图](dialects.md) |
| 查词条 | 按字面、读音、概念和例句找词，打开同一组各地的读法 | [查词与读音](reading.md) · [地方资料与工具](local-tools.md) |
| 录语料 | 录音、补词、纠错、投稿，按当前客户端和地区权限开放 | [审核与来源](curation.md) · [客户端能力](capabilities.md) |
| 我 | 账户、贡献、收藏、文件、设置与授权 | [身份与审计](auth.md) · [主题与外观](themes/README.md) |
| 分享与练习 | 从公开链接回到当前对象，区分自测报告与签发证书 | [分享](sharing.md) · [自测和查验](exams.md) |
| 管理 | 分配职责、编辑资料、发布配置 | [管理工作台](admin.md) · [分站配置](../stations/README.md) |

## 开发与运行

- [架构](architecture.md) · [URL 与文件](routes.md) · [前端](frontend.md) · [后端](backend.md) · [API](../api/README.md)
- [本地开发](development.md) · [检查命令](testing.md) · [构建告警](build-warnings.md) · [页面巡检](visual-checks.md)
- [部署](deployment.md) · [发布镜像](images.md) · [地区构建](../stations/build.md) · [后续工作](../TODO.md)

新增功能时，先用一个无资料的方言和一个具备相应资料的方言验证。再换一个品牌复用同一方言，确认换入口不会更改投稿归属、资料授权或证书签发范围。
