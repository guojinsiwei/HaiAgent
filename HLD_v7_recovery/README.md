# HLD V7 停滞恢复候选版

DSH 插件入口为 `src/plugin.mjs`。本版从冻结 HLD V7 派生，保留原 Critic、语义规划器和执行预算。新增模块 `src/outcome-recovery.mjs` 比较已执行的前台 Bash 回执。连续三次在同一已知工作区执行相同操作且输出指纹和退出码均相同时，它向下一步 Solver 提供三条证据，并将同一提议推迟一次。继续出现相同结果时，第六条执行回执可触发 V7 原有的 Advisor 调度。

恢复模块保留命令参数。对于显式删除并重新创建的带编号临时目录，它能识别仅变更目录编号的重复。输入、输出、已知工作区变化或新的执行动作会重新计算连续次数。主动重复验证仍可继续。一次推迟本身无法保证模型主动换路。

## 在当前工作区复验

从仓库根目录运行以下命令。原生入口测试通过现有依赖加载器使用冻结的 DSH 版本。

```powershell
node --no-warnings --loader ./HLD_cli/scripts/offline-dependency-loader.mjs --test HLD_v7_recovery/verification/*.test.mjs
node HLD_v7_recovery/verification/replay-paired-receipts.mjs
```

六条历史轨迹的回放见 [回放说明](verification/paired-replay-notes.md)。本地真实模型的动作、独立产物评分和 Token 用量见 [付费功能验收](verification/paired-local-paid/RESULT.md)。历史回放统计模块干预次数；真实题目通过与否以 TB2 官方评分为准。
