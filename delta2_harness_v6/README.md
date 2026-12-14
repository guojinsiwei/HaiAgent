# Delta2 Harness v6

v6 把语义探索的控制策略做成可继承、可编辑、可独立验收的规则表。固定部分负责提取结构化上下文、组织工具执行、预算、恢复和最终验收。可进化部分决定何时继续当前路线、普通复核、比较新路线或重评已有备选。模型权重保持不变。每道题内策略冻结，学到的规则只在批次之间更新。

## 一轮如何进行

1. [运行时](src/harness-step.mjs) 从当前路线及其工具回执构造 15 个有界字段，涉及工作区变化、公开检查、失败、重复查看、路线备选和切换记录。普通文件检查与调阅历史页分别处理。策略不接收题名、命令文本、未来步骤和官方得分。历史页通道缺少的原生字段置零。
2. [策略解释器](src/evolved-policy.mjs) 从上到下匹配至多 8 条规则，每条最多 3 个条件。初始规则表为空，使用 v2 的基础复核逻辑。新分支调用原 Planner。比较新路线需要当次明确评估当前路线和新路线，重评备选需要当次评价指定备选和当前路线。Planner 可以保留原路线。Monitor 关闭，Critic 开启。强制复核优先，周期复核最多推迟一轮，保留下一次 Solver 请求。规则没有停止、改预算或发工具命令的权限。
3. [反馈提取](evolution/feedback.mjs) 按题比较同配置的两次整题运行。实际动作产生差异时，优先看过题情况，两边都过才用用量决定偏好。相同工作区、相同内容的多页重复读取，或持续出现的失败，可以提出比较新路线或重评备选的假设。读两个不同文件不会单独触发这条学习路径。整题结果归到第一处已执行差异属于弱归因，单次动作的因果效果需要另做同状态分叉。
4. [规则生成器](evolution/induce.mjs) 从观测值枚举可解释的条件，按题去重和归一化。每轮最多新增、修改或删除一条规则，至少两道题支持，不能与本轮参与搜索的其他观测偏好冲突。首轮历史信号只用于提出候选，随后只使用最近两个开发批次的反馈。未获准的候选可以提供反例，不能覆盖已保留版本。
5. [代际控制器](evolution/cycle.mjs) 用独立开发批次逐题核验候选。每轮冻结源码、策略、题单和上一轮记录摘要。[验收程序](evolution/trials.mjs) 检查官方分数、镜像、调用用量、模型身份和动作执行链。只有实际完成工具步骤或成功执行对应的 Planner 操作才计入干预。任一原本通过的题丢分就拒绝晋级。至少两题执行了差异动作，全批及干预子集都要有新增通过，或在不丢题时同时降低总 Token 和共同通过题 Token。干预子集逐题留一也必须成立。
6. 批次用完、缺少支持或候选重复时结束进化。如果保留策略已变化，生成独立的 `final` 登记，比较空规则基线和保留下来的最终策略。留出集只进入 `evaluate`，不会更新代际记录。不产生有效变化时无需重复跑相同策略。

## 本地复现

需要 Node.js 24.4 或更高版本、相邻的 HLD 与 delta2_adaptive 工程，以及归档的 [历史页记录](../experiment_records/tb2-delta2-history-v5-20261213/checked-history.json)。以下命令从本目录执行，均不调用模型。

```sh
npm test
node verification/regression.mjs
node verification/replay.mjs
```

真实试验时，准备 JSON 题单，例如 `{"batches":[["dev-a","dev-b"],["dev-c","dev-d"]],"holdout":["test-a","test-b"]}`。示例名为占位符。各批次、留出组和初始诊断 9 题必须互斥。这项检查覆盖 v6 登记和诊断语料，不能证明整段研究历史从未见过这些题。

```sh
node evolution/cycle.mjs start STATE ROSTER.json
node evolution/cycle.mjs status STATE
python -B scripts/stage-v6.py STATE/round-001 --plan-only
```

`--plan-only` 只核对登记。实际打包在具备原冻结模板、题目缓存和 Docker 环境的 Linux 宿主执行，命令为 `python -B scripts/stage-v6.py ROUND DEST --task-cache CACHE`。脚本复用相邻 v5 的宿主工具，不会发起任务。正式调用沿用项目的线路核验和逐请求模型版本追踪要求，不能仅凭域名或预设地址判断出口。

```sh
node evolution/cycle.mjs advance STATE COMPLETED_CAMPAIGN
node evolution/cycle.mjs evaluate STATE FINAL_CAMPAIGN
```

每个完成的开发批次调用一次 `advance`。有下一轮时读取它返回的 `registration`。出现 `finalRegistration` 时仅对该目录登记的配对试验执行 `evaluate`。报告中每行数值顺序为初始策略、进化后策略。每组列出请求入口、模型、返回身份及物理请求数量。服务端只返回别名时标为具体版本未披露。

## 2026 年 12 月 13 日离线验证

[真实回放](../experiment_records/tb2-delta2-harness-v6-20261213/real-replay.json) 覆盖 9 题、17 条轨迹和 653 次历史页读取。每次留出一道题的所有轨迹，用余下题目生成规则。每段连续读取只取首个合格节点，遇到策略第一次干预就停止沿原轨迹推演。主分析每题取首条轨迹，5 题触发，其中 4 题下一步继续复读，光追 1 题没有。其余 4 题未触发。

| 全部 17 条轨迹 | 触发 | 下一步复读 | 下一步未复读 |
|---|---:|---:|---:|
| v6 按题留一 | 10 | 8 | 2 |
| 固定 3 次复读 | 10 | 8 | 2 |
| 固定 5 次复读 | 8 | 8 | 0 |

采样方式会改变结论。最初把重叠前缀全部纳入时没有生成规则。按连续段采样是在检查这组结果后增加的探索性分析。回放只能观察历史动作的后续，无法知道当时改变决策会多过几题或节省多少 Token。

用全部诊断数据单独生成的[首轮候选](../experiment_records/tb2-delta2-harness-v6-20261213/bootstrap/challenger.json) 在跨请求复读至少 2 次且本轮路线动作不超过 6 次时请求普通复核。[生成记录](../experiment_records/tb2-delta2-harness-v6-20261213/bootstrap/provenance.json) 标记为尚未晋级。比较新路线与重评备选的学习路径由本地模拟验证，真实开发批次尚未运行。

[28 项专项测试](../experiment_records/tb2-delta2-harness-v6-20261213/tests.log) 包含模拟配对晋级、继承、丢题回退、留出集隔离和宿主适配。[81 项回归检查](../experiment_records/tb2-delta2-harness-v6-20261213/regression.log) 包括 1 项原始对照和 80 项继承行为检查。未调用付费模型，未启动 Docker 或改动 v5 实验。
