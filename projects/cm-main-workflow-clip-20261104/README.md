# CM 主工作流自进化与回归验证（0.9.1-dev）

本版本把 Agent 主流程交给可版本化的工作流图执行，以普通测试、大嗨测试和独立任务验证筛选更新。任务经验用于后续探索避错，协作经验用于任务后的工作流改进。0.9.1 已按用户要求取消 CLIP 更新幅度限制，目录名沿用历史名称。正式 CM v06 保持冻结。最新测试记录见 `artifacts/LOCAL-VALIDATION.json` 和 `RESULT.txt`。

## 实际改变了什么

`agent_main` 图安排 Converter、Planner、Monitor、Solver、Critic，以及补证、恢复、动作派发和结束。节点表示一次原生能力调用，连线和条件决定接下来执行什么。Python 主机执行图给出的单步操作；主图模式不再调用旧 `_hld_prediction` / `_adaptive_prediction` 编排函数。修改图可以改变主流程中角色的调用条件、顺序和重试路径，已经用实际 Node 控制器及 Python Agent 的离线整链测试确认。

Solver 产生动作后，经原生 `propose` 门控交给 OSWorld 执行器，图暂停等待真实新观测。DONE 进入图中安排的验收步骤，最终仍由原生完成门控决定是否允许结束。角色定义、模型协议、证据合法性、计费和 GUI 执行器保留。合同必需检查等角色内部操作作为原子能力执行，其模型请求计入主图预算。

主图使用 JSON 保存，包括入口、节点、连线、分支条件及预算。人工建立的初始图有 42 个节点，见 `config/main-workflow.example.json`；模型以当前已发布图和协作经验为依据提出候选。任务开始后固定版本，中途不会切换到后台新发布的图。原 `before_solver` 子流程保留兼容支持。

## 候选如何验证

每代节点、操作、条件和连线的修改数量、入口变化、父图落点距离及预算变化比例均不再设 CLIP 门槛。执行前缀的变化比例只作诊断记录；即使全部片段发生变化，也可继续评测。与 20% 阈值配套的至少 5 个片段要求一并取消。变化较大本身不构成拒绝理由。

图仍须通过原生结构校验，包括合法节点类型、有效连线、可达性和终止路径。绝对执行上限保持为 64 个节点、每帧 96 步、16 次角色调用、4 次 Solver 调用、64 次实际模型请求；初始图的实际请求上限为 32。协议修复、传输重试和额外验收调用均消耗额度。图无法改写底层原生验收规则或模型计费机制。

免费覆盖预检检查正常与失败场景，至少有两个不同的冻结来源；同一任务/帧换名称或修改元数据重复加入会被拒绝。预检只对输入相同的步骤重放原始返回，遇到首个新模型输入立即停下并记录变化，不把旧返回用于新输入。它验证测试是否覆盖了候选的作用，不能据此认定质量改善。

候选经过原生覆盖预检后，继续真实局部大嗨测试和独立任务验证。发布要求原始输入及版本绑定、训练任务隔离、质量无回退，以及明确的质量或费用收益。失败候选保留旧版本，测试不足或证据不可核实时停止发布。大嗨测试负责局部回退检查，独立任务验证检查完整流程的影响。

## 从轨迹到下一代

任务执行记录角色输入、输出、交接、分支、门控及反馈。任务后的学习流程提炼 `kind: task` 和 `kind: collaboration` 两类经验；前者经过验证后供后续任务检索，后者帮助提出下一代主图。显式协作经验不进入解题角色的任务经验提示。

尚未发布的协作线索可供改进流程参考，始终标记为待验证假设；最多读取 8 条、占输入字符预算不超过 1/5，并继承其来源任务名单，防止训练与评估混用。图与经验随版本一起进入注册表，后台完成预检、局部对照、独立任务验证后发布。新任务加载 active，旧任务继续使用固定版本。

工作流图直接驱动控制器。任务经验仍通过检索进入相关角色上下文；这两条改进路径可以分别审查。

## 主图初始化与接入

明确建立主图基线：

```text
node cli.mjs init --registry /ABS/experience-registry --main-workflow yes
node cli.mjs prepare --registry /ABS/experience-registry --base-config BASE.json --out NEXT.json --mode enforce --learn yes
```

基础配置需要 SUZ 模式及 `structured_context`、`adaptive_recovery`、`active_verification`。初始化是一次开发迁移，不能计作从任务中学出的收益。已启用主图的候选保持 `agent_main` 模式；旧子流程迁移和移除主图需显式配置。候选可以调整主图入口。

主图后台测试集使用 `config/suite.main-workflow.example.json` 的结构，所有局部及任务案例明确指定 `intervention_scope: "main_workflow"`。示例路径与断言必须替换为实际冻结输入和独立检查；示例不授权 API 或 GUI。`config/background.example.json` 保持 `allow_live: false`。

后台配置及运行入口沿用原 CM：

```text
node cli.mjs background-init --settings /ABS/settings.json --config /ABS/background.json
node cli.mjs background-start --config /ABS/background.json
node cli.mjs background-status --config /ABS/background.json
node cli.mjs background-stop --config /ABS/background.json
```

worker 绑定父版本、源码、评测集和全部输入，跨重启保存预算及逐次账本；预留未结清时停止并保留预留。测试集未覆盖候选或冻结输入无法验证时进入 `blocked_coverage`，不会继续付费。发布前复验全部证明，父版本过期时停止该候选。

## 原始轨迹与大嗨测试

主图每帧开始前自动保存 `main-workflow-traces/F*/`：原控制器、配置、Solver 历史、同步观测及原始模型请求/返回。最终记录完成边界、合成标识和原账本字节前缀哈希。`python.main_workflow_trace.freeze_main_trace(run_dir, frame_id, destination)` 可从完成的原生产记录生成独立 fixture，不接受手工替换模型输入。

冻结副本包含 `main-entry.json`、`main-prefix.json`、原 JSONL、`trace-status.json`、截图、账本、`freeze_source.json` 及 `freeze.json`。当前局部入口为 `before_main_entry`；支持初始入口，以及旧图在入口等待新观测后的下一帧。任意图中间位置、未完成请求、未来截图和合成源轨迹不能用作付费主图大嗨测试。

局部对照运行到首个动作等待 GUI 的边界或原生终结门控即停止，不执行 GUI。需要后续观测时标为需要交互，不能沿用已分叉轨迹的未来截图。局部效果与完整任务收益分别记录。

## 本地验证

```text
python -B verify_local.py
```

脚本将 Windows TEMP/TMP 指向项目 `.test-tmp`，运行管理层、Node 运行时、Python 管理层、原生 Agent 回归及桥接测试，记录日志、哈希和源码前后是否一致。测试使用合成返回验证工程机制，真实模型请求为 0，GUI 动作为 0。本开发版尚未部署，当前没有新主图的真实收益结论；历史预算不沿用。

