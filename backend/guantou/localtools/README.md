# 地方资料与合成试读

[路由](urls.py)中，`/local-tools/` 返回某个方言可用的资料包，`city-speech/` 与 `accent-speech/` 处理合成预检、生成和播放。先分清页面缺少资料，还是某条读音无法合成。

## 资料包没有出现

从 [LocalToolPacks](views.py) 查所选方言和站点范围，再按下面的顺序追踪。

- [内容校验](content.py)检查导入结构和引用。[发布与下架](models.py)维护资料包当前启用的修订。分享练习题时还要核对指定修订是否可读。
- 缺少本地资料时，`parent_pinyin_for` 在站点范围内核对上级资料的 `also_for`。旧限定码必须能唯一解析回所选点位。共享拼音资料中的 `reference_for` 仅返回命中的限定码。`parent_kinship_for` 检查亲属资料的 `allow_as_reference` 和站点范围。
- [公开字段](public.py)筛选可展示的资料和读音。[亲属称谓展示](presentations.py)将关系计算入口关联到官方集盒。计算入口缺失时，检查资料包的 `official_topic` 与主题可见性。

## 读音无法合成

从 [city_speech_check](city_speech.py) 或 [accent_speech_check](accent_speech.py) 进入对应的预检流程。[自动选读](synthesis_plan.py)依据所选方言的公开资料匹配词和单字。[连读处理](connected_speech.py)核对连读证据与口音映射。缺音或候选冲突时先核对输入与证据，保留不可用结果。

[资料格式与发布](../../../docs/platform/local-tools.md) · [现有语音资料的适用范围](../../../docs/stations/pxm/migration.md#pending) · [返回后端应用地图](../README.md)
