# 站点、开关和资料

遇到“这个站点看不到某个入口”或“入口可见但操作被拒绝”，先记下请求的主机、客户端和所选方言，再从[站点接口](urls.py)查起。

| 排查顺序 | 代码和判断依据 |
| --- | --- |
| 确认请求落在哪个范围 | [站点登记](../config/station_registry.py)提供主机配置。[StationMiddleware](stations.py)解析请求，把站点、客户端和允许访问的方言范围放到请求上 |
| 查看首页展示配置 | [product_profiles.py](product_profiles.py)解析产品、选择已发布修订并过滤推荐内容。检查[后台发布](profile_admin.py)和[布局选项](profile_layout.py) |
| 查看客户端动作 | [capabilities.py](capabilities.py)处理通用开关。[effective_actions](stations.py)再合并客户端和祖先地区的规则。上级明确关闭的动作不能由下级重新放开 |
| 查看所需资料是否可用 | [辞书能力接口](../lexicon/capabilities.py)按方言检查资料、工具包和语音条件。具体资料如何继承见[地方工具](../localtools/README.md) |

追踪写操作时，在 [stations.py](stations.py) 查对应入口如何调用 `require_action` 或 `check_submission`，再核对[资源授权](../guantou/v2_permissions.py)。修改页面布局不会给用户授予管理权限。

复现时可以对照[分站范围用例](test_stations.py)、[读写联动用例](test_community_rules.py)和[产品发布用例](test_product_profiles.py)。平台规则见[客户端能力](../../../docs/platform/capabilities.md)。

[返回后端应用地图](../README.md)
