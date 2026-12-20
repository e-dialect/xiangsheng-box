# 文件上传、引用和播放

排查录音时，先拿到投稿的 `media_id`。它对应 [RecordingMedia](../guantou/models.py)。启用受管存储时，[MediaAsset](models.py) 还记录用途、所有者和状态，底层内容由 `MediaObject` 管理。相同内容可以有不同的授权与引用。

## 上传成功却无法播放

- [`/files`](urls/__init__.py) 和 [`/files/`](urls/assets.py) 都进入 [views.py](views.py) 的 `files`。音频先经过[校验和转码](audio_processing.py)，返回可供投稿的媒体地址。在工程目录运行 [`python manage.py probe_audio`](management/commands/probe_audio.py) 可检查转码环境。
- 投稿时，[submission_asset](recording_media.py)核对上传者和占用情况。[signals.py](signals.py)把录音的保存与删除同步到[受管引用](assets.py)。
- 播放走[下载路由](urls/downloads.py)。[recording_media](recording_media.py)先查投稿归属、站点范围和可见条件，再检查受管文件状态。隔离中的文件不能播放。后台文件预览另走 [asset_views.py](asset_views.py)。
- 权限通过后仍读不到内容，再查[私有存储](private_storage.py)或数据库内保存的音频。[历史公开文件](storage.py)使用独立的文件键规则，受控录音应保留访问检查。

## 盘点与回收

[历史盘点](management/commands/audit_legacy_media.py)读取离线清单，输出脱敏结果。重复内容和长期未访问都需要核对实际引用与授权。

[受管文件回收](management/commands/cleanup_managed_media.py)默认预演。先分清过期临时文件和已隔离文件，到 [assets.py](assets.py) 检查引用与清理条件。需要恢复时先看 [asset_restore](asset_views.py) 的权限检查。若对象仍被别的文件引用，不要直接删除存储对象。

[受管媒体用例](test_managed_media.py) · [平台访问规则](../../../docs/platform/auth.md) · [返回后端应用地图](../README.md)
