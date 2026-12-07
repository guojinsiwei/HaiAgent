# ZH：工作流进化的提案、验证与版本选择调研

调研时间：2026-11-07。本次通过 GitHub 连接器读取三个官方仓库的实际实现，固定提交后重新读取主循环并核对内容一致。没有运行这些项目或调用付费模型。

三个项目均允许候选经历试验、失败和继续修改，搜索过程无需每一代都胜过父代。它们主要维护离线搜索档案，不能把“存入档案”直接解释为“在后续线上任务中发布生效”。ZH 可以借鉴其探索方式，同时明确记录候选、试用、发布、实际继承与最终成绩。

## 1. AFlow / MetaGPT

固定提交：`11cdf466d042aece04fc6cfd13b28e1a70341b1f`。

**提出。** 从历史高分轮次中采样父工作流，将源码、算子说明、修改经验和日志交给模型，输出新的 Python 图及提示词。`GraphOptimize` 通过 Pydantic/ActionNode 接口组织输出。重复的修改说明会被要求重新生成；主优化入口捕获执行异常后进入后续轮次，不能把这里描述成完善的“错误反馈自动修复”。[优化主循环](https://github.com/FoundationAgents/MetaGPT/blob/11cdf466d042aece04fc6cfd13b28e1a70341b1f/metagpt/ext/aflow/scripts/optimizer.py)

**验证。** 默认每个候选对该数据集的验证集完整执行五遍，记录均分和费用；具体题数取决于下载的数据集，源码没有统一的“只验两题”规则。[执行入口](https://github.com/FoundationAgents/MetaGPT/blob/11cdf466d042aece04fc6cfd13b28e1a70341b1f/examples/aflow/optimize.py)、[评估循环](https://github.com/FoundationAgents/MetaGPT/blob/11cdf466d042aece04fc6cfd13b28e1a70341b1f/metagpt/ext/aflow/scripts/optimizer_utils/evaluation_utils.py)、[全验证集选择](https://github.com/FoundationAgents/MetaGPT/blob/11cdf466d042aece04fc6cfd13b28e1a70341b1f/metagpt/ext/aflow/scripts/evaluator.py)

**选择。** 候选文件与成绩都会保存。高于父版本的候选记为成功经验，其余记为失败经验；后续选择父版本时保留初始版本和高分历史版本，以均匀分布与分数加权分布混合采样。差候选能够为继续搜索提供信息，无需在保存前通过严格的逐代胜出判定。[经验记录](https://github.com/FoundationAgents/MetaGPT/blob/11cdf466d042aece04fc6cfd13b28e1a70341b1f/metagpt/ext/aflow/scripts/optimizer_utils/experience_utils.py)、[父版本采样](https://github.com/FoundationAgents/MetaGPT/blob/11cdf466d042aece04fc6cfd13b28e1a70341b1f/metagpt/ext/aflow/scripts/optimizer_utils/data_utils.py)

## 2. ADAS / Meta Agent Search

固定提交：`2702bee8fefda42255efc5be9f60e3bd3db96ae4`。以下数字来自 MGSM 实现，各任务目录的配置可不同。

**提出与修复。** 模型读取既有方案档案，生成包含 Python `forward()` 的候选；随后进行两轮反思。执行异常会将真实错误加入上下文，让模型调试，默认 `debug_max=3`。单个角色输出也有补齐缺字段和移除多余字段的处理。ZH 应借鉴有界错误反馈，证据引用等有语义的字段不能通过猜测补齐。[MGSM 主循环与调试实现](https://github.com/ShengranHu/ADAS/blob/2702bee8fefda42255efc5be9f60e3bd3db96ae4/_mgsm/search.py)

**验证与选择。** 默认验证 128 题、重复一次；评估结果计算 bootstrap 置信区间。评估后直接追加方案档案，没有“比父版本严格更好才入档”的条件。测试阶段使用不同的数据区间，默认 800 题。代码会把近零准确率当作一次调试原因，但这也无法证明每个最终入档方案都有提升。[同一源码中的 `search()`、`evaluate_forward_fn()` 与参数默认值](https://github.com/ShengranHu/ADAS/blob/2702bee8fefda42255efc5be9f60e3bd3db96ae4/_mgsm/search.py)

## 3. Darwin Gödel Machine（DGM）

固定提交：`a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2`。

**提出与修复。** 从已评估的代理档案选择父版本，结合失败案例诊断并修改自身代码。诊断 JSON 提取失败会有限重试；代码修改通过工具执行，保存补丁和日志，在独立容器中评估。搜索父版本的默认权重同时考虑得分和已产生子代数量。[外层搜索](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/DGM_outer.py)、[诊断及自修改](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/self_improve_step.py)

**分阶段验证。** 当前 SWE 路径默认先运行 10 题，成功至少 4 题才追加 50 题，默认各运行一次。源码还定义了 140 题大集合与 `full_eval_threshold` 参数，但所审阅 `self_improve_step.py` 没有执行该第三阶段；不能据此写成“每候选执行 200 题”。[实际执行分支](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/self_improve_step.py)、[10 题集合](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/swe_bench/subsets/small.json)、[50 题集合](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/swe_bench/subsets/medium.json)

**保留。** 默认 `keep_all`：通过基本评估完整性检查的候选全部加入档案，允许得分低于父代。可选 `keep_better` 也只要求达到初始代理分数减去默认 0.1 噪声容差。入档检查要求评估结果字段齐全、至少产生一个非空补丁、完成最小题数；保留失败分支有助于寻找后续突破。[档案更新](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/DGM_outer.py)、[最小完整性检查](https://github.com/jennyzzt/dgm/blob/a565fd2d1dca504ef5104a7cc0f3bdc4ab9b4fd2/utils/evo_utils.py)

## 对 ZH 的建议

1. 提案增加有界纠错，将真实校验错误、合法字段和可引用来源重新交给模型。缺失证据继续要求模型引用真实轨迹；禁止自动编造步骤或把相同图计为进化。
2. 候选保存与上线选择分开。合法的新图即保留，完整记录成功和失败经验；降低到持平可试用，让后续任务能够收集实际执行证据。工作流变化次数与任务成功率分别报告。
3. GUI 任务昂贵，采用预先冻结的小规模配对检查，再用后续训练阶段与最终保留集观察收益。由 16 对完整任务缩减到 2 对是 ZH 的工程取舍，三份源码没有共同采用这一数字。
4. 工程故障标记证据不足，保留已经完成且绑定任务、源码、版本的检查。候选不得因为一次环境启动失败被判为算法退步，也不能靠跳过全部失败样本获得发布资格。
5. 小样本持平只支持“允许试用”，无法支持“已证明提升”。最终保留题保持独立，旧六组照常完成；第七组明确标注不同发布策略，比较实际继承率、工作流变化、成功率与总费用。

以上是研究与设计建议，具体已实现和已部署内容以 ZH 的实现、验证和启动回执为准。
