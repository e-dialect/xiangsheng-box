# 乡声集盒界面与样式

本文件给出查找界面实现的入口。颜色和尺寸随主题、字号及设备宽度变化，以运行时样式为准。

| 需要调整 | 从哪里开始 |
| --- | --- |
| 颜色、字阶、间距、圆角 | [设计变量](src/styles/tokens.scss) · [主题及外观](../docs/platform/themes/README.md) |
| 页眉、返回、分享和主导航 | [页面壳](src/components/PageShell.vue) · [主导航](src/services/axisNavigation.js) |
| 宽屏和折叠屏 | [分栏容器](src/components/DualPaneFrame.vue) · [页面状态](src/services/layoutState.js) |
| 读音与证据、文白及推读标签 | [读音展示约定](../docs/platform/reading.md) |
| 表单、反馈和确认 | [控件选用](AGENTS.md) · [反馈服务](src/services/feedback.js) |

按页面主任务决定视觉层次。正文与卡片留白可进入详情，播放、收藏、补录等操作分别响应。图标提供能读出的名称，关键授权与撤回操作保留必要文字。主题色、深浅模式和导航位置在不同页面保持一致。

修改后按[页面巡检](../docs/platform/visual-checks.md)检查触摸与键盘、浅色与深色、小屏及展开屏。站点名称和默认方言来自[登记配置](../docs/stations/README.md)，共用页面不写死某个站名。
