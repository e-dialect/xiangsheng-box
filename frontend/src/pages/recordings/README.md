# 录音投稿从哪里查

从 [create.vue](create.vue) 的 `onLoad` 看入口。录音进入 `startRecording`。补词、纠错和写文章交给 [ContributionEditor](components/ContributionEditor.vue)。补词和纠错共用 `correct`，由目标词条编号区分。

## 题卡快录与同乡核音

主导航「录语料」进入[贡献首页](index.vue)。它按主方言请求公开目录，每页最多 10 条。缺音词条进入现有录音表单，保留词条、方言、草稿和逐条授权。只有收到对应词条与方言的成功投稿回执，才返回下一题。取消、错误或改录其他词条时原题保留。

题卡投稿成功后，返回相同口音的题卡页可查看刚提交的录音。回执只在当前登录会话内短暂传递录音编号，打开后由详情页重新读取投稿状态。待审、退回或撤回的录音不能生成公开分享卡。见 [#676](https://github.com/e-dialect/xiangsheng-box/issues/676) 和[题卡验收](../../../tests/e2e/contribution-cards.spec.js)。

核音需有同方言的公开录音和唯一有效的主词条关联。播放有实际进度后才能选择「我也这么说」或「我的读音略不同」。写入前再次匿名核对录音，沿用现有使用反馈接口。自由录音、写词与专栏、草稿箱仍可单独进入。

## 切换内容形式

“录乡音”“补词与纠错”“写文章”共享入口，各自保留当前编辑状态。草稿箱用单独入口。切换前要检查设备是否仍在录制、文件是否正在选择或提交，切换后停止试听并清除精确地点授权。返回本页时先核对账号。保留在当前页面的编辑内容不等同于已持久化的草稿。

## 试听正常，投稿音频却不对

人声偏短的提示只供试听参考，不禁止单字投稿。两侧底噪稳定且能辨认出持续发声时，处理版会按有效帧的能量和整段峰值适当调高轻声。左右声道使用同一增益。新录音生成处理版后，试听与投稿共同使用当前版本。点击「切回原音」可更换，草稿一直保存原音并记住选择。恢复草稿时在本机重建处理版。如果重建失败，可以试听原音，由投稿人决定是否改用原音。

[AudioCapture](../../components/AudioCapture.vue) 采集原音。处理版从 `prepareAudio` 进入包内的[平台解码与临时文件处理](services/audioPreparation.js)，裁剪和降噪算法在[信号处理](services/audioPreparationSignal.js)。先核对 `audio_selection` 和 `submit` 保存的音频路径。部分平台保存草稿时会移动临时文件，上传时需要使用保存后的路径。

## 口音确认与授权

[录音页](create.vue)恢复草稿时沿用草稿中的有效口音。没有草稿时优先采用补录链接指定的口音。只有未指定口音的新录音才能自动采用常用口音。指定口音失效或格式有误时，保留录音与文字，由投稿人明确选择。关闭选择器不会改动草稿。目录不可用时先重试，确认有效口音和发声人授权后才能上传。精确位置另行征求同意。

## 草稿、上传与投稿

- [草稿列表](drafts.vue)缺少记录，查 [draftOwner](../../services/recordingDrafts.js) 的当前归属。能看到文字却无法试听，查 [restoreDraftAudio](../../services/recordingDraftAudio.js) 能否恢复本机文件。
- 上传成功却找不到投稿，在 `submit` 中分别核对 [uploadFile](../../services/file.js) 返回的音频地址和 [createRecording](../../services/entryRecording.js) 返回的录音编号。期间若切换账号，检查 `hasCurrentOwner` 的结果。
- 口音看 `usage_dialect_id`，实际录音地点看 `recorded_place_id`。更细位置沿[地点选择](components/PrivatePlacePicker.vue)和[地点服务](../../services/recordingLocation.js)追到 `private_location`，检查授权和清除逻辑。公开分享不得携带私有位置。

[登录后恢复编辑](../../services/README.md) · [平台声音与地图](../../../../docs/platform/dialects.md)

本人快录只出现在主口音精确匹配、已有正式词面和释义的待录题卡上。按住开始，松手结束，网页可按住空格或回车，也可用 Esc 取消。有效录音以独立草稿打开完整编辑器，预填词面和可修改的释义。发声人授权和明确提交仍在原编辑器完成，也可以继续用「录下这个词」进入原有手动流程。
