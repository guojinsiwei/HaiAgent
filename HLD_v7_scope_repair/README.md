# HLD V7 片段修复版

本版从 `HLD_v7_evidence_repair` 的冻结树 `e73e8900e4be` 派生。DSH 插件入口是 `src/plugin.mjs`。改动针对历史轨迹里三种可复现的情况。

- 求解器只替换临时工作目录编号，反复执行相同检查。新版在可识别的临时目录重建过程中核对输入、复制目标和实际测量，再决定是否提示换一种观测。引用回执、说明理由后可以继续采样。
- Monitor 两次调用之间出现一串相同回执。下一次原定评审可以看到近期的重复记录，同时判断后续观测提供了哪些局部进展。目标变更、符合条件的新证明和过期证据会限制这条提醒。
- Solver 自建检查通过后，规划和评审可以对照执行过的检查、输出标记、目标产物和声称覆盖的条件。单凭自建检查自己的成功标记，Critic 只能确认局部一致性。

从本项目目录执行以下命令可以检查源码锁、运行宿主回归并重放历史片段。运行环境为 Node.js 24 或以上，依赖由 `package-lock.json` 固定。

```sh
npm test
npm run test:workspace
npm run test:core
node verification/scratch-replay.mjs --write
node verification/snippets/check-alerts.mjs
```

实验沿用原 DSH 的每题 400 次共享模型调用、600 次工具、7,200 秒和 20 元配置。片段验收单独记账。每次调用使用真实公开任务和截点前的观察，只请求一步决定。所有模型输入、回答、用量以及未达到目标的中间版本都保留在验收目录。[片段验收报告](verification/snippets/results.md) · [源码锁](verification/source-lock.json)
