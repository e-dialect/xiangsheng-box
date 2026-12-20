# 主资源路由

从 [工程路由](../../config/urls.py) 进入 [注册表](__init__.py)。这里的资源直接挂在站点根路径。定位接口时可先看[按 URL 排列的索引](../../../../docs/platform/routes.md#api)。

- [entries.py](entries.py) 注册词条、义项、写法、概念和读音。[recordings.py](recordings.py) 注册录音、词条关联、使用佐证和证据。[资源视图](../v2_views.py)负责处理请求。
- [curation.py](curation.py) 同时包含整理队列的普通路径和需要注册的视图集。排查时先核对[整理授权](../v2_permissions.py)，再看[动作执行过程](../v2_governance.py)。
- 方言、方言圈、自定义集盒和评论从[注册表](__init__.py)直接进入。自定义集盒、评论与点赞在 [restoration.py](../restoration.py)。

## 添加或挪动接口

这些模块向同一个 `DefaultRouter` 注册资源。先完成 `register`，再读取 `router.urls`。保留原有的 `basename` 和注册顺序，[接口契约检查](../../../../tools/api_contract/check_contract.py)会读取这个注册表。

遇到 `/concepts/` 或 `/entries/` 下的关系查询，先查[辞书扩展](../../lexicon/urls/__init__.py)。工程优先匹配这些路径，反向解析使用 `lexicon` 命名空间。改动后用[路由边界用例](../../config/test_urls.py)核对普通详情、关系查询和格式后缀。

[返回后端应用地图](../../README.md)
