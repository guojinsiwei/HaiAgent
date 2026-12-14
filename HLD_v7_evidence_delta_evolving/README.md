# DeltaEvidence-Evo v1

本版从 2026 年 12 月 8 日冻结的 Delta（`5e342ae55aae`）派生，运行入口为 `src/plugin.mjs`。本版求解源码树为 `920a4bf2c857`。沿用 Delta 的终端回执编号、增量面板、语义规划、换路和独立验收。新增的可学习参数是“在某种停滞或复查场景下，优先比较哪个路线维度”。可选维度来自原 Planner 的假设、实现机制和目标边界。版本和逐文件差异见[源码锁](verification/source-lock.json)。

## 一次进化怎样发生

1. 离线读取开发题的 Harbor 官方分、原生退出记录和 DSH 日志，将换路决定与同一路线的实际调用和完整回执关联。最终过题且换路后有公开检查通过，可以给该方向正向证据；换路后尚无通过的检查、又出现有执行证据支持的停滞，会形成反向证据。每题在同一场景、同一维度最多贡献一票，重复尝试不能扩大权重。
2. 开发题给出的证据足够时，生成独立的候选策略快照。求解时只在触发类型匹配、当前路线至少有两条被引用的完整执行回执时，把一条简短建议加入本次 Planner 请求。Planner 按当前任务证据做决定。历史命令、题解、任务名和回执原文不进入这条建议。
3. 用相同配置在独立开发验证题上对跑父版与候选。核对官方分和实际模型请求用量，并要求至少一条修改后的建议与选中维度相符，且关联到真实执行和回执。逐题分数均持平或提高时才允许晋级；全部同分时还要求整组总 token 减少。这是版本选择规则，单次配对仍含模型采样波动。验证结果、候选与晋级快照分别保存，可通过选用原快照回退。下一代继承已晋级策略和已使用的题目清单。

这种做法取自 CV 项目 SAGE 对候选的生成和筛选。SAGE 以实际执行路径、独立题目上的官方结果和总 token 比较图版本。本版把可变对象缩小为 CLI 语义探索策略，并把“收到建议”与“沿对应方向实际执行”分别记录。[SAGE 实现](../SAGE_v11/src/sage11/evolution.py) · [CV 实验记录](../projects/sage-evolution-diagnostic-20261125/诊断报告.txt)

## 复现本地结果

在本目录使用 Node 24.4 及以上版本，继承测试复用同一工作区中的 DSH 离线依赖。

```sh
npm test
node verification/regression.mjs
node evolution/cli.mjs propose verification/historical-train.json verification/example
node verification/historical-replay.mjs
```

本次三个历史 HLD 开发任务共提取出 9 段可归因的换路记录，其中 5 段再次停滞。两个不同任务在重复观察后分别尝试调整解释或实现方法，又发生停滞；生成的候选建议是检查故障是否位于另一个目标边界。这条建议属于对替代路线的假设。两道独立历史题共回放 39 次规划请求，视频棋局题匹配 13/35，G-code 题匹配 0/4。这批固定回放衡量适用范围；生成新版动作、官方成功率和在线 token 消耗仍待配对实测。[候选策略](verification/example/candidate-c1a8b5fd0eb405210680cfa1937aca307745acc4b280081c67e105c504de355b.json) · [逐题回放](verification/historical-replay-report.json)

## 接入下一次实验

使用本目录的插件和原 Delta 的 DSH 原生求解入口。每个候选验证 worker 在启动前设置以下环境变量。

| 变量 | 值 |
|---|---|
| `HLD_ROUTE_POLICY` | 宿主控制、题目工作区以外的候选 JSON 绝对路径 |
| `HLD_ROUTE_TASK_ID` | Harbor 的准确 `result.task_name`，每题单独设置 |
| `HLD_ROUTE_TRIAL` | 测试 candidate 快照时设为 `1`。正式 active 快照可以省略 |

首代父组使用冻结 Delta 或本包关闭策略的普通求解路径。后续父组加载上一代 active 快照。启动时检查原有预算、模型和镜像都对齐。策略加载状态写入 `route_evolution_context`；实际规划记录在 `route_evolution_decision`。配置缺失、策略无效、题目已参与进化或恢复时身份不匹配会停用建议，原求解流程继续。

训练清单格式见 [historical-train.json](verification/historical-train.json)。验证题应在查看分数前选定，保留两组完整试次目录，每组保留其原生 campaign 协议、预算、镜像、DSH 状态、计费和评分回执。验证清单示例如下，路径相对于清单所在目录。

```json
{
  "schema": 1,
  "split": "validation",
  "pairs": [
    {"taskId":"example-task","parent":"control/jobs/job/example-task__parent","candidate":"trial/jobs/job/example-task__candidate"}
  ]
}
```

运行 `node evolution/cli.mjs assess VALIDATION.json OUT CANDIDATE.json` 对完整题单做配对核验。退出码 0 代表生成 active 快照，2 代表未通过晋级，1 表示输入或取证错误。后续用 `node evolution/cli.mjs propose TRAIN.json OUT ACTIVE.json` 生成新一代，在对应验证清单中用 `parentPolicy` 指定同一父快照。正式测试集单独保留。初始交付包含一个候选，尚无在线晋级记录。
