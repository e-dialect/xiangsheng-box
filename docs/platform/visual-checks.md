# 页面巡检

[页面配置](../../frontend/src/pages.json)决定注册路径。[巡检用例表](../../frontend/tests/e2e/fixtures/visualReviewMatrix.js)为每个页面提供一次可复现的访问，包括路径、查询参数、访客或成员身份和对应记录。页面数量取当前配置，截图数量取本次测试输出。

在 `frontend` 运行以下命令。浏览器流程需要按[测试说明](testing.md)先启动开发栈。

```sh
yarn test:unit PageRoutes VisualRouteMatrix DocumentationLinks
yarn wait:e2e:h5
yarn test:e2e:h5 tests/e2e/v2-visual-regression.spec.js
```

- [路由检查](../../frontend/tests/unit/PageRoutes.test.js)对照真实页面、命名路径、导航、预加载、分包和[源码索引](routes.md#pages)。[文档检查](../../frontend/tests/unit/DocumentationLinks.test.js)核对平台、分站和模块 README 中的相对链接和章节锚点。[用例检查](../../frontend/tests/unit/VisualRouteMatrix.test.js)验证每个注册页恰有一个巡检目标。入口页注册为 `/pages/index`，网页打开时显示 `/`。
- [视觉流程](../../frontend/tests/e2e/v2-visual-regression.spec.js)覆盖页面、主导航的主题和身份组合、加载及失败等状态。判断是否真正到达目标、文字可读、按钮可触达、详情可以返回。方言圈目录显式传 `view=all`，避免误入默认详情。
- 另看短横屏、折叠屏展开、放大文字、键盘选择与窄屏卡片。地图和详情切换时，播放按钮不应触发整卡跳转，分享应指向当前公开对象。
- 浏览器夹具不能证明微信真机的分享卡、登录回调、录音授权或音频播放正常。真机证据单独记录，截图不含账号、未公开内容或精确位置。
