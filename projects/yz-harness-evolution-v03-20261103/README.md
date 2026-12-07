# YZ 0.3：记忆管理与信息传递的有界自进化

> 最新质量收益测量：两组完整真实Solver配对的局部决定相同，截图审查持平，合计账本费用增加5.35%；尚无可确认正收益，继续保留实验候选。详见 `quality-20261103/RESULTS.txt`。

> 后续验证（2026-11-03）：新增12项普通测试通过；4份真实学习状态已精确重建，1份实际改变输入。3次真实模型请求已结清，正常共享返回两路门控通过，变化样本A/B均输出截断，收益未判定。完整方案和结果见 `validation-20261103/PLAN.txt`、`validation-20261103/RESULTS.txt`。下文验证描述保留本版首次实施时的范围。

本版基于此前独立冻结的生产 YZ 0.6.1 开发。旧调度候选已撤回，源码与实验记录保留；新运行时不包含调度覆盖模块。正式运行目录没有被替换。

这一版让同一任务内的使用反馈改变 Harness 的信息呈现策略。Monitor 的返回经过生产控制器接受后，已执行动作关联的记忆得到一次 effective/ineffective 记录。每条记忆至少积累两个不同 E，按最近八次反馈形成 -1/0/+1 的检索偏好；旧反馈会逐步退出窗口，因此偏好能够随后续经验反转。回执 unknown 保持原义，关联反馈不证明记忆正确、动作执行成功或因果收益。

**记忆管理**作用于原生检索、预算筛选后已经显示的完整记忆记录：调整自由记录的顺序，保留适用条件、争议标记与证据引用。当前路线绑定、显式历史请求和有争议的记录保持位置。首版不增加检索候选、不重写记忆正文，也不把负反馈转换成永久失效。

**信息传递**使用这些偏好调整 Planner、Solver 的结构化历史顺序。Solver 需要裁剪上下文时，较低优先级的历史先被移出请求；当前观测、最近记录和路线绑定的历史保留完整内容及已提供的引用证据。超出软预算会报告 soft overflow，不能为满足字数预算删除必要信息。因此本版也可能增加部分请求长度，尚无成本降低结论。

学习记录与策略修订保存在任务检查点的 `contextEvolution` 中，事件名为 `context_evolution_updated` 与 `context_evolution_decision`。重复 E 不重复学习，拒绝的 Monitor 返回不能更新学习器。读取检查点时复算账本、分数和历史的一致性，并检查任务及配置身份。新任务从空学习器开始，不跨任务携带 M/E 或自动继承策略。

## 运行方式

使用本目录的 `yz_source` 运行时。`prepare` 只写配置，不启动任务；保留原模型、推理参数、预算与其他运行设置，同时清除旧调度策略字段。原配置需要已经启用 `structured_context` 和 `adaptive_recovery`。

```powershell
node cli.mjs prepare --base-config EXISTING_CONFIG.json --out NEW_SHADOW_CONFIG.json
node cli.mjs prepare --base-config EXISTING_CONFIG.json --out NEW_ENFORCE_CONFIG.json --mode enforce
node cli.mjs rollback --base-config NEW_ENFORCE_CONFIG.json --out NEW_OFF_CONFIG.json
```

默认 shadow 会学习和记录候选决策，但发给模型的请求保持原样。enforce 才应用学到的呈现调整。关闭后走原生上下文路径。不同模式的检查点不混用，以上配置用于独立新运行；没有接管已有环境或自动恢复 GUI 的行为。

配置中的 `context_evolution_source_sha256` 是导出时源码的溯源记录。它不替代部署校验；准备真实测试时应重新计算锁并冻结全部输入。

## 验证与限制

`artifacts/STATUS.json` 和 `IMPLEMENTATION.txt` 记录最终检查结果。生产控制器集成测试使用明确标注的合成场景，验证两次独立、已接受的反馈确实改变后续呈现，以及错误反馈、固定记录、检查点恢复和验收角色隔离。

`audit-frozen.mjs` 使用32份已有真实冻结片段，核验全部原始文件哈希，逐一比较 Solver、Planner、Monitor、Critic verify、Planner contract 的上下文。它验证 off/shadow/未学习 enforce 的等价性、调度和归档不变；没有用人工填写的学习状态冒充真实学习结果。

```powershell
node --test tests/*.test.mjs
python -B tests/bridge_smoke.py
# 在 yz_source 目录运行原生套件；Windows 将 TEMP/TMP 指向可写的项目临时目录
node --test tests/*.test.mjs
# 输出目录必须为新目录，保留此前结果
node audit-frozen.mjs artifacts/another-frozen-audit
```

本轮未发起真实模型请求，尚未证明学到的顺序提升成功率、减少遗漏或降低费用。已有正式历史46条轨迹中18个任务存在同一记忆至少两次已接受反馈的线索，仅用于确认信号可得性；没有将历史终态重构成真实在线学习切片。

后续局部模型验证的具体约束见 `REGRESSION-PLAN.txt`。这是一版任务内、有限策略空间的自进化原型，跨任务策略晋级仍需真实对照证据。
