# Reference lineage

THLD v2 的源码独立编写。下列文件只用于提取行为契约、失败模式和实验边界，没有作为运行时依赖，也没有复制源码片段。

## SAGE 重构方法参考

| 文件 | SHA-256 | 提取的设计原则 |
|---|---|---|
| `SAGE_v6/src/sage6/runtime.py` | `30f38c689ef70341b1dee2272119838ccad5d9262d562f0ff519eaa71b53dd22` | 运行时拥有调度、重规划取消与验收阶段 |
| `SAGE_v6/src/sage6/memory.py` | `b20d918622daa108ee2dcc369921c13cf3c9c5e857f18a67465c37e9e2cfe70a` | 目标依赖、证据生命周期与事务修改 |
| `SAGE_v6/src/sage6/workflow.py` | `6756b08fb89e59f6f3d4e6afd56c575e47577001b75f166ec1e8d334271a683b` | 声明式、受限、可校验的演化空间 |
| `SAGE_v6/src/sage6/evolution.py` | `03532a5cfea737a2c93571827d5b3006ec09f0dd596323d5d10b82897c88b5d8` | 训练/验证隔离、父子配对与不可变发布 |

## HLD 行为参考

| 文件 | SHA-256 | 保留的行为 |
|---|---|---|
| `releases/DH-routing-v1/.../error_routing.py` | `b3464172af8729014784c690c70fec979c9ca7c2512e1ebb71041ac2a3b41347` | 局部纠错、侦查、独立验收和有界回溯 |
| `releases/DH-routing-v1/.../lean_runtime.py` | `fb1505e078e792fc4df6f9b411f3adf74fb3dc5aa6c3595fa00afa362e7840c7` | DSH 前的 HLD 调度与共享预算行为 |
| `releases/DH-routing-v1/.../semantic.py` | `0192724c9927093914e38848a108a922fceed8aee4780b608265ad154ca84f82` | 语义进展与证据驱动的路线判断 |
| `releases/DH-routing-v1/.../subgoals.py` | `390518df3e1fbef752e7402326e5c748073b8e737f38547bae6fd85e7e1070ca` | 未完成要求持续可见的子目标账 |
| `experiment_records/longcli-dh-routing3x7-20261008/protocol.json` | `a1e67922458aca84909b61910f5f92269af13a253ccb43f6104b1db1283195b2` | 历史 HLD 1342 的实验配置和机制边界 |

## 新实现的差异

旧 HLD 的 Python actor/JSON 命令协议没有迁入。THLD v2 使用官方 DSH 原生工具和 Cordis 事件。SAGE 的截图、GUI 动作、视觉相似度和 Converter 没有迁入。新写的 `TerminalSieve` 负责终端回执到结构化事实的映射；`HypothesisLedger` 和 `ArtifactLedger` 共同定义 CLI 语义探索。

历史 T-HLD 轨迹仅由 `scripts/replay-history.mjs` 以零执行方式读取。回放结果不会成为运行时依赖，也不会修改历史数据。
