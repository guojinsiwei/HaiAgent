# 完整修复实验的 mini-SWE-agent 底座

`mini.bridge.solve` 执行一个完整的修复任务。两组共用 Google [ReasoningBank 中的 mini-SWE-agent 1.10.0](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/third_party/src/minisweagent/__init__.py)，版本固定到 `ed80611788292ea739f1effd31f16c53823b8a0d`。入口直接运行上游 `DefaultAgent.run`，允许在隔离仓库内编辑、执行测试并提取补丁。上一级的 `methods.py` 是早期只读调查模块，本入口不导入它。

## 调用接口

在实验目录运行，Python 3.12 和 Jinja2 足以执行任务。调用方负责启动隔离环境、控制预算、收集模型版本和计费回执、生成与选择经验、评测补丁。

```python
from mini.bridge import solve

result = solve(goal, memory, query, execute, limit)
```

`goal` 为原始题目，`memory` 为当前任务选中的经验文本。空字符串使用无记忆模板。有记忆时调用上游的 `selected_memory` 参数，统一追加到系统提示。该入口不向模型传入实验组名称。若需每轮调整经验，应由外部调用方在当次请求上实现并单独记录。传给回调的消息是独立副本。

每次 `query(messages, index)` 返回一段助手文本。题内 `index` 从 0 连续递增。上游发现 Bash 代码块格式错误，会把格式提示追加到历史，下一次模型调用照常计入 `limit`。`execute(command)` 返回含字符串 `output` 和整数 `returncode` 的字典。非零退出码作为命令观察保留。模型和执行器抛出的异常直接传给调用方，包括上游原本会转为继续对话的超时。桥接层不自行重发请求，也不加载模型客户端、用户配置、环境凭据或网络依赖。上游内置美元计数关闭，所有费用限制由 `query` 执行。

返回字典含 `status`、`patch`、`steps`、`messages`。状态 `Submitted` 表示命令输出首行触发上游提交标记，之后的文本原样作为 `patch`。这只表明交出补丁，是否解决任务须看独立评测。状态 `LimitsExceeded` 的补丁为空。`steps` 统计对 `query` 的调用次数。若计费接口内部包含重试，物理请求次数应从外部账本获取。

## 来源与改动

[默认代理](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/third_party/src/minisweagent/agents/default.py) 对应 `upstream/default.py`。仅将类型协议导入改为包内相对导入，`protocols.py` 摘自[上游初始化文件](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/third_party/src/minisweagent/__init__.py)，避开用户目录初始化和 dotenv 加载。测试会还原导入行并校验 Git blob 与上游一致。

[SWE-bench 配置](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/third_party/src/minisweagent/config/extra/swebench.yaml) 原样保存在 `upstream/swebench.yaml`。本地 `build_config.py` 使用 PyYAML 将其中的 agent 配置转换成 `agent.json`，将详细推理展示要求和示例改成简短的可检验目标 `CHECK`。原生单命令格式、编辑和测试说明、观察截断、提交命令均保留。运行时直接读取 JSON，覆盖步数上限和计费方式。

本目录只随附求解循环所需的上游源码。[mini-SWE-agent 的 MIT 许可](https://github.com/SWE-agent/mini-swe-agent/blob/v1/LICENSE.md) 及 [Google 项目的 Apache 2.0 许可](https://github.com/google-research/reasoning-bank/blob/ed80611788292ea739f1effd31f16c53823b8a0d/LICENSE) 分别存于 `upstream/LICENSE-MIT.txt` 和 `upstream/LICENSE-APACHE.txt`。

## 离线验收

在实验目录运行 `python -B -m unittest mini.test_bridge -v`。测试使用固定回复，在临时 Git 仓库通过真实 Bash 修改并检查文件，再比较原生提交结果与暂存区补丁。测试还覆盖上游文件校验、记忆差异、格式错误、长输出截断、计数上限和回调异常。测试不调用模型，无需外部仓库和网络。
