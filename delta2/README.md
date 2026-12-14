# delta2 · 语义探索工作流自进化

delta2 从 [2026-12-08 冻结的 Delta](../HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/FREEZE.json) 派生。贡献一负责把终端输出整理为结构化上下文。贡献二利用运行轨迹调整下一代 Agent 的探索流程，具体决定哪种停滞需要独立提出备选路线、何时比较路线、由谁将选择提交给原生规划器。

## 一代如何产生

[候选生成器](evolution/propose.mjs) 从已评分的开发题读取规划、实际工具回执和后续进展。至少两个不同任务出现支持同一改动的行为，才会提出候选。每代修改一个触发条件对应的角色序列。可选序列有“规划”“提案→规划”“提案→比较→规划”。已有环节在多个任务中反复失效、回退路径又实际恢复进展时，后代也可以删减环节。触发条件和角色词表由研究者预设，具体修改由数据选择。

[运行时](src/workflow-runtime.mjs) 直接执行生成的角色序列。提案角色给出两条基于不同假设的路线，比较角色选择当前路线，并写下继续或换路的可观测条件。原生规划器校验路线，Solver 执行工具。如果比较阶段指定了精确的检查，宿主把后续实际匹配的完整回执交还给规划器复议。新增角色的请求计入原预算，Solver 保有下一步执行空间，最终交付沿用原 Critic。发给求解端的文件仅含版本摘要和可执行分支。

[单代编排器](evolution/generation.mjs) 在运行前登记留出题，通过现有实验宿主取得父子两组的 Harbor 试次，再调用[晋级验收器](evolution/assess.mjs)。两组关闭跨任务记忆，使用一致的模型、任务、镜像、限制和配置。任一题官方得分下降就保留父版。候选晋级有两条路径：

1. 实际执行过变更分支的题有官方得分提高，其余题均未退化。
2. 所有配对得分持平，整组总 Token 和实际执行过变更分支的题的合计 Token 都下降。

验收器复核角色调用、路线实际执行、清理状态和供应商逐请求结算。通过后输出下一代父版。训练题和已经用于晋级的题随谱系登记并排除，求解器在新题从空跨任务记忆开始。

## 本版实测

三道历史开发题共记录 9 次实际执行的换路。生成的[第一代程序](workflows/program-eae699fd65699cbe005c48922c7eb12f65af0d3490eb5f6acc3effc65924f89f.json) 将“反复观察却没有进展”对应的流程从单次规划改为“提案→比较→规划”。在另两题的 39 次历史规划请求上，该条件命中棋局题 13/35 次、G-code 题 0/4 次。

在命中条件的可重放片段中，按原始规划输入最短选取一个棋局卡点。父子两组使用同一本地 qwen2.5-coder:3b、空跨任务记忆、相同状态和采样设置。初版两个流程都未通过路线校验。缩短角色输入、将路线展开交给宿主后，同一片段上父版调用 1 次，共 16,398 Token，换路理由未通过原生校验。子版调用 3 次，共 5,466 Token，规划器接受路线 D7。这项对照只测到路线接纳。官方整题分数和完整求解成本仍待测量，当前产物为候选。[初版记录](verification/local-probe.json) · [修订后同片段记录](verification/local-probe-final.json)

## 在本仓库复现

使用 Node.js 24.4 或更新版本，在 delta2 目录执行。继承测试使用同工作区的 HLD_cli 测试设施，历史回放读取清单指定的本地归档，带 local-model 参数的命令使用本机 Ollama 已安装的 qwen2.5-coder:3b。

```powershell
npm.cmd test
npm.cmd run test:delta
npm.cmd run replay
node verification/replay.mjs --local-model
$candidate = node evolution/cli.mjs propose verification/historical-train.json .runs
$program = node evolution/cli.mjs export $candidate .runs
```

宿主使用 [DSH 插件入口](src/plugin.mjs)，启用 enabled、full 和 semanticPlannerEnabled，并指定 workspace 与独立的 auditDir。将 DELTA2_WORKFLOW 设为任务工作区以外的程序文件绝对路径。省略该变量时使用父版种子。下一次正式配对评估可调用：

```js
import {runGeneration} from './evolution/generation.mjs'
import {loadTraining} from './evolution/propose.mjs'

const generation = await runGeneration({
  training: loadTraining('verification/historical-train.json'),
  taskIds: heldOutTaskIds,
  directory: operatorDirectory,
  runOrResume: evaluationHost.runOrResume.bind(evaluationHost)
})
```

这里的 evaluationHost 是实验宿主。回调接收 runKey、arm、taskId、workflowId、validationId、programPath，按 runKey 恢复或取得同一试次，在每组启动时设置 DELTA2_TASK_ID、DELTA2_VALIDATION_ID 和 DELTA2_WORKFLOW，返回已完成的 Harbor 试次绝对路径。宿主需让各组实际使用相同配置，并提供验收器读取的官方评分、运行日志和原始结算文件。编排器保存候选、题单、试次位置、验收决定及 nextParent。后续调用传入上一代 nextParent 和新的开发、验收题即可继续。
