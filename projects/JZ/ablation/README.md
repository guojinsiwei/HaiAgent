# 三类经验消融

四组采用同一模型、low 思考强度、相同题目和每题预算配置。完整组与每个去除组配对比较。每组使用新任务目录；所有组共用一个实验总预算硬上限，保留逐任务账本，不沿用旧实验的预算授权。

| 组 | 实际干预 |
|---|---|
| full | 保留三类经验及冻结的新工作流 |
| without_local | 禁止 Monitor 写入任务内 TaskMemory；保留任务历史、语义状态、当前证据和验收 |
| without_task | 删除跨任务 task 经验，保持同一工作流 |
| without_collaboration | 删除跨任务 collaboration 经验，恢复进化前工作流，移除其执行策略 |

这套入口评估训练后冻结的经验与工作流。训练仍使用现有批量学习和验证发布流程；验证题不参与学习，各组在测试期间不会继续进化。因此结果衡量已有经验和工作流的使用效果，不代表四条独立在线学习曲线。后续若测随题量增长的效果，应在每个训练检查点重复同一套独立验证，不能拿验证成绩指导候选生成。

当前真实复测尚无新图，完整组与协作消融组的调用关系可能相同。prepare 会记录 collaboration_effect_available=false，此时不能声称协作经验提升或无效。任务内消融针对可复用 TaskMemory，保留必要的当前观察和历史事实。

## 文件与使用

`prepare.mjs` 生成四组配置，默认 allow_live=false，关闭验证期间的任务后学习，重新计算经验配置哈希。输入 LEARNED/INITIAL 为原生 runtime-config 的输出或其中 config。INITIAL 必须是跨任务学习前的空经验主图配置；LEARNED 应使用验证发布后的配置。工具允许研究者显式输入候选，但这不会使候选获得发布资格。

在 JZ 目录执行（文件名为待提供的实验输入）：

```powershell
node ablation/prepare.mjs BASE.json LEARNED.json INITIAL.json prepared-ablation
python ablation/run.py --configs prepared-ablation --manifest MANIFEST.json --training-tasks TRAINING.json --examples OSWORLD_EXAMPLES --output NEW_RUN
```

第二条默认只核验和输出计划。MANIFEST 沿用快速批次 tasks 格式，含 id/domain/split/task_sha256；TRAINING 是所有训练任务 ID 的列表，或带 training_tasks 的候选元数据，必须包含历史协作经验继承的训练来源。泄漏、任务哈希变化、源码变化均拒绝运行。

启动时还需显式添加 `--execute --budget-cny 本轮授权金额 --vm-path VM路径`。在有 OSWorld、Node、已配置模型环境变量 SUZ_API_KEY 的 Linux 实验环境执行，使用新输出目录。配置与源码应在目标机器重新生成，不复用过期源码锁。脚本逐题轮换四组顺序，单次 run_osworld 各自新建并重置环境；出现异常或资源耗尽就停止。创建输出目录下的 USER-STOP.json 可阻止下一题启动。

```powershell
python ablation/summarize.py NEW_RUN
```

汇总保留缺失、异常与原始评分，只对四组都完成有效评分的题计算平均官方分数、费用和请求数。小样本不自动作显著性或收益结论。

准备工作不调用模型、不启动 GUI。本轮源码变更后需要新的源码锁，既有远端冻结实验不受影响。
