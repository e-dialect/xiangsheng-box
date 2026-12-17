# 前端构建告警门禁

[CI](../../.github/workflows/ci.yml)分别运行 H5 和微信小程序的 checked build。在 `frontend` 用锁文件安装依赖后，运行与 CI 相同的检查。

```bash
yarn build:h5:checked
yarn build:mp-weixin:checked
yarn test:unit BuildWarningAudit
```

[审计器](../../frontend/scripts/build-with-warning-audit.mjs)先检查构建退出码，再扫描移除 ANSI 颜色标记的标准输出与标准错误。命中 warning、deprecated、Browserslist、Vite `(!)` 或 UniApp 新版本提示的行会使检查失败。当前无登记的允许项，审计器仅对 Vite reporter 标记有明确跳过规则。规则由 [BuildWarningAudit.test.js](../../frontend/tests/unit/BuildWarningAudit.test.js)验证。

处理告警时先定位来源和目标端，再在同一锁文件与环境下复现。组件依赖或打包边界变更时可比较入口产物、相关路由产物和明暗视觉。记录版本、构建条件和差异来源。主题依赖图见[主题实现与验证](themes/architecture.md#runtime)，其循环依赖与适配器约束另有单测。

构建日志检查覆盖编译阶段。浏览器运行日志、真机行为和部署条件按[测试说明](testing.md)分别验收。
