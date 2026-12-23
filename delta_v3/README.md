# Delta v3 · 上下文感知的语义探索

v3 基于桌面固定 v2 的源码 `c063151d04f7` 和复核策略 `version=2, stallThreshold=3`。保留 Solver、语义路线规划、任务内记忆、检查点和独立终验 Critic。关闭独立 Monitor，移除 Advisor 的自动调用和手动咨询工具。这个版本不做跨题学习。

## Planner 如何承担督导

初始规划和正常的窗口复核沿用原路线协议。重复观测、检查失败循环、相同错误族、持续拒绝，以及结构化上下文记录的异常会触发复核。长时间只读可以向下一次复核提供线索，单靠它不会要求立即换路。一次复核内，Planner 把判断、解释、能区分假设的检查、不同结果会改变的前提和回执 ID 一起发回。低优先级告警不能覆盖已经排队的循环事件。

原有路线选择器继续负责资格判断。正常窗口允许沿用当前路线，确定陷入循环时会排除旧路线。Solver 从 `semantic_planner.active_route.review` 读取当前修订的建议。系统拒收未提供的引用、把控制拒绝当成执行证明的判断和格式错误的诊断。异常时若路线有效但诊断不合格，保留原计划，按 `origin=fallback` 记录。有效诊断记为 `origin=explicit`。路线更新会清除上一版建议。所有检查仍由 Solver 自主执行，最终成功以官方评分为准。

## 离线复验

在仓库根目录使用 Node 24.4 或更新版本。两项 DSH 集成测试使用本地模拟响应，覆盖持续排查、循环换路、建议清除和终验。另两项检查引用校验、去重、作用域及冷却。

```powershell
node --no-warnings --loader ./HLD_cli/scripts/offline-dependency-loader.mjs --test delta_v3/verification/*.test.mjs
```

三组的对照计划、版本清单和只读汇总脚本位于 [实验记录](../experiment_records/delta-v3-12-20261218/README.md)。
