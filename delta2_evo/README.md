# Delta2-Evo

本版从 [12 月 13 日原始 v2 归档](../experiment_records/desktop-delta2-20261214/Delta2-v2-20261213-c063151d04f7.zip) 构建，原始源码指纹为 `c063151d04f7`。固定组和候选组使用同一份新工程，默认 [v2 空策略](profiles/v2.json)，正式报告需把这一组标成 v2 + 共用工程保护，与历史原始 v2 分列。

## 探索机制

贡献一保留上下文感知的语义探索。结构化上下文提供任务要求、工作区变化、执行结果和公共检查。Planner 按协议 3 组织路线，Solver 执行，Critic 负责验收，独立 Monitor 关闭。初始侦察 3 步，常规窗口 12 步，复核冷却 4 步，停滞阈值 3。两组共用 v8p 的流式响应校验、计费保护和后台进展确认。新增等待只针对能核实的新进度，不能代替验收或重置任务预算。

贡献二在整题结束后优化 Harness 的探索策略。策略文件只含受限的状态与操作映射，不写入训练题号、轨迹、指令或答案，也不调整模型权重。执行期间策略冻结，每轮在新任务上评估上一代与候选。无规则命中时执行原始 v2 的规划路径。

| 结构化状态 | 可进化的决策 |
|---|---|
| 初次规划 | 使用独立提议步骤生成两条候选后择优，或在一次规划中比较两条路线 |
| 有备用路线 | 指示 Planner 显式复评原路线与备选，或扩展不同机制的候选 |
| 无备用路线 | 扩展新方向，保留继续推进当前路线的选择 |
| 原路线受阻 | 一次规划、独立提议后规划、提议后比较并设计辨别性检查再规划 |
| 重复读取或失败 | 在至少四个完整动作后提前复核。已有进展、未完成操作、编辑或未知工作区会抑制该干预 |

控制点见 [exploration-policy.mjs](src/exploration-policy.mjs)。原有强制复核、换路差异校验、候选可用性与最高分选择继续生效。每次决策依次核对调度、实际采纳、路线切换和执行回执。只有对应版本的选中路线产生了完整执行回执，才计作该策略已落实。采纳本身不能证明收益。

## 训练与验证

[首轮清单](datasets/pilot.json) 含 AppWorld Train 和 SWE-Gym 各 12 道训练、6 道留出验证题。AppWorld 按场景分组，SWE-Gym 按仓库分组。TB2 历史回放只用于检查实现。数据版本与来源见 [数据说明](datasets/README.md)。

- 训练共两代，每代两个域各 6 道新题。根据父代实际遇到的状态，优先覆盖不同状态，每次仅改一个决策，每代最多评估两份候选。先完成父代，再对同一批题进行独立求解。两代最多 72 次求解。
- 任一域通过数下降就淘汰。通过数持平时，共同通过题至少 3 道，过半省 Token，共同通过总用量下降至少 5%，去掉节省量最大的一题后仍须节省，并且全题总量下降。全体与实际干预子集分别检查。通过数上升时要求干预子集也有净增益。每个训练候选至少落实在两道题上。
- 最终只在留出组比较第零代与最终候选，最多 24 次求解。策略至少在四道题落实，两个域均需覆盖。训练没有产生候选则直接保留第零代。验证未过也回到第零代。本轮筛选阈值是开发选择，留出集用于决策，正式论文还需独立测试集。
- 预设 RelayCore `gpt-6.2-sol`、low。400 次物理请求、600 次工具、7200 秒解题、单题估价上限 50 元。宿主单独核算账单，导出供应商、返回模型、版本、快照、指纹与重试。只返回别名时具体版本未披露。工程故障和不完整结算单独留档，正常零分参与比较。

## 使用和进度

从工作区根目录执行以下命令。生成计划和离线测试均不访问付费 API。

```sh
node --no-warnings --loader ./HLD_cli/scripts/offline-dependency-loader.mjs --test delta2_evo/verification/*.test.mjs delta2_evo/host/*.test.mjs delta2_evo/infra/*.test.mjs
python -B -m unittest delta2_evo.datasets.test_datasets delta2_evo.verification.test_dispatch
node delta2_evo/verification/replay.mjs
node delta2_evo/evolution/cli.mjs delta2_evo/datasets/pilot.json experiment_records/delta2-evo-pilot-20261214/study
```

[回放记录](../experiment_records/delta2-evo-pilot-20261214/replay.json) 使用原始 v2 的 12 份去标识日志。固定候选集合、评分与可用状态后，32 次被接受的选择和其中 11 次换路与原记录一致。34 次规划启动中其余两次没有可重放的成功选路。额外的 40 条历史轨迹只用于统计复核机会。上述结果不能推断新模型回复、整题成功率或 Token 收益。

[待运行清单](../experiment_records/delta2-evo-pilot-20261214/study/pending.json) 当前为第零代 12 题。真实运行依赖 Linux 宿主、新建的隔离容器和题目资产、DSH 原生执行循环、锁定出口的可信代理与独立计费服务。宿主通过 [run_study](run_job.py) 提供 launch_solver 回调。回调收到 job、spec、directory 和 evo_policy，在独立工作进程调用 [installSolver](host/README.md)，并由外层强制执行超时和单题预算。按 [传输约定](infra/README.md) 核验出口，禁止美国 CDN 与未核实回退。凭据和评分文件不得进入任务工作区。

协调器在每批完成后重新核对源码、协议、策略、环境和物理请求，自动进入下一批或输出 final-policy.json。遇到故障会停止继续派发，保留尝试记录。修复并核查异常账单后重新进入同一研究目录即可跳过已完成作业。当前没有启动常驻服务、付费调用或正式 Docker 评分。
