# OpenCUA 单智能体语义探索

当前版本 `single-semantic-0.1.7`，43项代码测试通过。经验适用性改为逐项
条件判断，由程序汇总布尔结论；已用8次真实返回验证正反例，并通过最新
完整生产入口重放。占位符导致的三个原始协议失败及修复范围均保留在
[最新修复记录](v017-test-20261102/RESULTS.txt)。分项视觉判断仍由模型完成。

此前0.1.5单步输出修复和经验矛盾记录见
[此前测试](v015-test-20261102/RESULTS.txt)。

此前0.1.4：30项机制测试通过；一轮8次真实局部模型
调用完成后，两个反馈片段在最新版本重新生成并通过，六个原始返回通过完整
生产入口重放。分阶段结果、保留的失败及范围见
[最新修复测试记录](v014-test-20261102/RESULTS.txt)；上一轮记录仍保留在
[此前修复记录](final-repair-test-20261102/RESULTS.txt)。
尚未进行完整GUI任务或官方成功率验证。

固定0.1.4的完整新生成局部测试：六个决策5个通过、两个经验检查均通过，
GitLab有一次虚构未来流程的输出被拦截。详见
[当前版本真实测试](v014-fresh-20261102/RESULTS.txt)。

对应 day3 文档的第一项贡献：任务相关语义观测 → 候选路线比较与选择 → GUI
交互 → 反馈 → 有适用条件的经验更新 → 后续探索。一个智能体在同一次模型
返回中完成这些工作，无独立 Converter、Planner、Monitor、Critic 或角色间通信。

`yz_single.agent.SingleAgent` 继承项目当前 SHA 固定的 OpenCUA 基座。
保留原生截图输入、历史、提示词主体、动作解析、Windows 滚动适配；复用已有
GUI 动作边界及费用/API 接入代码。模型、推理档位、输出上限从传入配置继承。
新增语义区块经过事务验证后提交，动作仍走 OpenCUA 原生解析器。

每个 `predict` 最多调用一次 `client.complete('single_agent', payload)`。
生产 MeteredClient 的物理传输恢复是否发生，由原配置决定并记录账本；复现
严格一次物理尝试可配置 `transport_recoveries: 0`。模型协议或动作错误抛出
`AbortTurn`，阻止 OpenCUA 隐含的五次重试，不返回能力失败 `FAIL`。
终止声明来自同一个模型，正式成绩必须由 benchmark 官方评分器产生。

## 接口

```python
from yz_single import SingleAgent, AbortTurn

# 复用现有 OpenCUA model-config.json 中 solver_model、max_output_tokens、
# base_url、计费/凭据环境变量/API 并发配置；不要在代码中写入密钥。
agent = SingleAgent(config, '/absolute/path/to/fresh/task-run')
try:
    response, actions, info = agent.predict(instruction, {'screenshot': png_bytes})
    # 使用原 benchmark GUI 执行器执行 actions，取得公开执行回执：
    agent.record_feedback(status='success', public_message='GUI executor accepted action')
    # 下一次 predict 传入执行后的真实截图，才生成相应 E 转换记录。
except AbortTurn as exc:
    # 记录为工程中断/轮次上限，保留全部日志；不要写成模型零分。
    print(str(exc))
```

每项任务使用新实例与新目录，经验初始为空。当前任务经验记录 claim、when、
outcome、status 及实际 E 证据；每轮重用前需用当前截图检查适用条件。新反馈
可更新同一经验或标记失效。候选路线记录适用条件、步骤和证据，可保留、拒绝
或切换。未确认的执行回执保持 unknown。相同像素的连续截图仍保留不同 F
编号，以便判断动作无效及停滞。原始截图、模型输入/返回、语义更新和费用账本
分别留存。不从截图外读取页面状态、文件、DOM 或评分器。

`max_steps` 默认 100，按 predict 观测/动作轮次计。正式实验跨尝试的累计轮次
仍应由现有 formal_round_policy 外层统一约束。此实现是独立消融版本，尚未
加入原正式调度，不会替换多智能体 YZ，也不恢复已停止的优化候选测试。

## 验证

在项目根目录运行 `python -m unittest discover -s tests -v`。测试使用注入的
固定返回客户端，经过真实 OpenCUA 基类与动作解析；覆盖路线切换、带条件经验、
适用性检查、经验失效、截图归因、事务回滚、非法动作、一次调用和终止边界。
上述自动测试属于代码机制测试。另有真实局部模型测试记录，但尚未完成GUI
整题效果验证，不能据此声称完整成功率或整体耗时改善。

来源和差异见 `upstream-lock.json`、`source-lock.json`；基座 vendor 文件保留
原项目已记录的最后轮动作保护补丁。独立模型验证或 benchmark 调度需要给
这个新方法冻结单独版本、配置、任务集合和结果命名空间。
