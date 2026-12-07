# SAGE_v5

SAGE_v5 基于服务器实际运行的 SAGE 3.0.3（现命名 **SAGE v4**）。v4 冻结源码和来源清单在 `../releases/SAGE_v4`；旧服务器路径、实验结果和计费账本保持原样。

本版保留 Converter、Planner、Solver、Monitor、Critic 五角色，将原先的固定顺序候选扩展为条件工作流。角色实现、GUI协议、环境和计费接口使用 v4 基础；工作流表示、子目标证据记忆和进化接口为本版新实现。

## 已实现

- `workflow.py`：候选数据包括角色节点、条件边、可重复节点、局部策略文本、各角色上下文选择和证据容量。候选必须保留五角色；单次调度最多48次节点访问，模型仍受原调用和时间预算约束。
- `runtime.py`：统一解释工作流；Monitor反馈、重复操作恢复和受拒绝的终止声明均沿该入口调度，无图外隐式追加Planner。
- `memory.py`：Converter的任务义务转为稳定子目标ID；Monitor按ID更新状态。任务里程碑证据单独保留，Critic可请求查看较早的关键画面；反证会使旧证据失效。
- `evolution.py`：只从train轨迹抽取失败上下文；候选可改变控制流、局部策略或信息流。父子候选按题交错评价，保留提议、假设、派发意图、评估和选择结果。候选身份与公共实验条件分离，支持路径未变的策略改进。
- 项目调用与维护层调用继续分开计费。环境评分保持官方逻辑。

## 安装和验证

```powershell
python -m pip install -e .
python -m unittest discover -s tests -v
sage-v5 --validate default-workflow.json
```

## 接入真实任务

`sage5.experiment.run_case` / `run_batch` 是统一执行入口，沿用 v4 的 `create_desktop(task)` 和 `create_model(task)` 工厂接口。参数 `graph` 接收 `Workflow` 工件；默认使用 `default_workflow()`，旧日志字段 `graph_id` 记录新的策略ID以兼容审计工具。底层有真实GUI操作和官方评分能力的环境由既有OSWorld/Surf适配器提供。

```python
from sage5 import Workflow, Trace
from sage5.experiment import run_case

policy = Workflow.load('default-workflow.json')
# task、create_desktop、create_model由部署入口提供；禁止把密钥写入工件。
grade = run_case(task, create_desktop, create_model,
                 trace=Trace(output_directory), graph=policy,
                 split='validation', case_version=environment_revision)
```

学习入口 `evolve(parent, training_directories, validation_ids, propose, evaluate, out)`：

- `propose(state)` 调用已计费的提议模型，返回 `{workflow, hypothesis}`。state包含当前候选和训练轨迹片段；示例合法结构见默认工件。提议模型可生成新的节点、边和策略文本。
- `evaluate(task_id, policy)` 在新环境通过 `run_case` 执行，返回 `Trial.from_run(directory)`。
- `evolve`拒绝train/test混入学习经验、训练验证题重叠、未清理或无完整成绩/Token的评价。调用方负责沿用共享实验预算及选择集冻结规则，提议费用应计入学习费用。

## 范围与实验状态

本次完成本地实现、离线五角色闭环、候选学习发布测试、源码编译及wheel构建，未启动新付费实验。固定回复与合成截图测试只验证执行语义，不能证明真实任务成功率。

当前子目标来自任务起始拆解；支持条件角色图，但尚未提供任意代码变异、命名的递归子流程、在线跨任务技能库或自动多轮搜索调度。选择器仍采用配对质量不下降后择优，尚未实现边界候选重复复核。真实训练由已有实验工厂接入后执行；下一批需使用未参与本次轨迹诊断的测试题。

五角色职责、预算、动作解析和评分器不属于候选可修改范围。策略文本是有边界的任务指导；角色输出schema及原题要求保持权威。
