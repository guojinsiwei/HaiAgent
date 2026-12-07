# HLD V7 revision

**状态：未通过真实轨迹的防循环验收。** WAL 中 161 个独立调用执行了完全相同的命令，退出码、输出和工作区都相同。Raman 中也出现至少 110 次连续重复。WAL 的恢复提醒已送达模型，后续调用仍在重复。[原生回执审计](../HLD_v7_recovery/verification/tb2-revision-live-cycles.json)

本版在 V7 的命令行求解流程中修改了三处。DSH 仍负责执行命令和保存原始终端回执，语义规划器、Solver 和 Critic 使用同一份任务轨迹。

- Solver 每步接收发生变化的路线、缺口和证据索引。宿主压缩上下文或恢复会话时，控制器重新发送当前状态。Solver 可以用 `kz_history` 调取完整记录。
- 在同一工作区中，三步命令及各自结果隔多轮完整重现时，Solver 会收到引用两组证据的提醒。它可以换路，也可以继续验证。
- Solver 主动提交后，Critic 区分公开检查发现的反例、缺失的交付物和检查器自身故障。检查器故障会给 Solver 一次核验机会；同一交付状态再次提交且没有新证据时，记录为 `submitted_unverified`，交官方评分。该状态本身不计成功。

## 离线复验

在本工作区根目录运行以下命令。依赖加载器使用已有的冻结 DSH 安装。

```powershell
node --no-warnings --loader ./HLD_cli/scripts/offline-dependency-loader.mjs --test HLD_v7_revision/verification/*.test.mjs
```

原生入口测试用固定模型响应驱动真实 shell。相同八步操作的模型可见文本长度记录在[上一版](verification/native-loop-previous.json)和[本版](verification/native-loop-receipt.json)。这些值以字符计量。付费任务的 Token 用量来自代理计费日志。

## TB2 对照

新版运行 `distribution-search`、`db-wal-recovery` 和 `raman-fitting`，每题一次。前两题对照冻结 V7 已归档的同配置成绩；Raman 的历史预算较低，本轮另设冻结 V7 同期对照。模型为 deepseek-flash，温度 0，关闭 thinking，每题最多 400 次模型请求、600 次工具调用、7,200 秒和 20 元。三题均用于诊断，单次成绩无法估算全量 TB2 成功率。

[冻结对照的成绩与配置](../HLD_v7_recovery/verification/tb2-critic8-selection.json) · [四条作业的状态及用量](../HLD_v7_recovery/verification/tb2-revision-diagnostic-status.json)
