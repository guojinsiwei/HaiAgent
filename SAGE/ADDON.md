# SAGE Addon 0.1

这是保留宿主执行循环的 Codex 外挂原型。当前 OSWorld 实验部署及 sage3 解题代码未修改。
外挂依赖现有 SAGE 的 Graph 合法性检查和成对验证规则，独立实现经验存储、宿主钩子和角色调度。

## 已实现

- Codex `UserPromptSubmit` / `PostToolUse` / `Stop` 钩子，使用标准 JSON stdin/stdout。
- SQLite 持久化经验、会话、角色路径和外挂模型调用；经验按 scope 隔离。
- Converter、Planner、Monitor、Critic 为外挂角色；Solver 委托给原宿主。
- 开始时注入任务和相关经验；每五次工具调用检查一次；连续相同调用或明确失败触发恢复路径。
- 默认规则模式无额外模型调用。配置模型后四个辅助角色可调用真实 API。
- 训练结果需由评测程序显式提交。test / validation 禁止写入经验。
- Graph 候选生成和基于成对验证结果的审查；输出独立文件，不自动切换运行中工作流。
- 未知 API 请求保留 reserved 状态，同会话禁止继续提交；失败记录不自动重放。

## 安装与接入

在 SAGE 目录使用独立虚拟环境安装：

```powershell
python -m pip install -e .
sage-addon --config C:/path/to/addon.json install C:/path/to/benchmark-workspace
```

复制 `addon.example.json` 为自己的配置。数据库相对路径以配置文件所在目录为基准。
install 合并目标工作区的 `.codex/hooks.json`，保留已有钩子并创建首次备份；不会编辑 Codex 源码。
通过 Codex 原生钩子信任流程启用扩展，不跳过权限或沙箱。每个 Benchmark task 应创建独立宿主会话。

默认规则模式可直接验证经验注入。启用模型辅助角色时，在配置中加入：

```json
{
  "model": "YOUR_MODEL_ID",
  "base_url": "YOUR_OPENAI_COMPATIBLE_ENDPOINT",
  "api_key_env": "SAGE_ADDON_API_KEY",
  "max_tokens": 1024,
  "request_timeout": 60
}
```

密钥只从环境变量读取，配置中不保存密钥。外挂用量在数据库 calls 表单列。
这部分属于方法开销，正式评测时需与宿主实际用量相加。实验维护层仍另外统计。

## 经验与进化

训练配置设置 `split: train`，由评测程序提交如下 outcome 文件：

```json
{"scope":"osworld-verified-development-v1","task":"Save document as docx","lesson":"Check the selected file format in Save As before confirming.","score":1.0,"split":"train"}
```

```powershell
sage-addon --config train.json learn outcome.json
sage-addon --config train.json propose candidate.json
sage-addon --config train.json review candidate.json validation-evidence.json review.json
```

propose 需要模型，仅读取当前 scope 下的训练经验，生成未验证候选。
review 的 evidence 结构为 `training_task_ids`、`parent`、`candidate`，后两项为
`sage3.evolution.Trial` 字段组成的数组，必须来自实际成对验证执行。
审查沿用原 SAGE 对任务划分、图身份、比较条件和成功率优先的检查。
只有 review.approved 为 true 的图才应复制到后续配置；发布、冻结由实验驱动器显式完成。
测试配置使用冻结图和训练经验，禁止根据测试成绩更新经验或候选。

## 当前边界

- 本版完成了协议与本地进程验证，尚未完成真实 Codex + OSWorld 端到端成功率评测。
- 没有附带 OSWorld 桌面工具服务；需将截图和 GUI 操作接入宿主，且基线使用完全相同工具。
- Critic 在 Stop 时记录检查建议，不延长宿主执行、不替代官方评分；后续需验证更深的完成核验接入。
- 默认规则角色用于接入验证；不能将规则模式称为已验证的五角色模型系统。
- 当前经验检索为简单词项匹配，复杂语义和中文检索效果未验证。
- Graph 自动搜索的整轮评估调度未接入外挂；propose/review 提供候选与审查入口。
- 预算当前限制每会话外挂调用次数；没有套餐费用硬上限。默认关闭模型，宿主费用由评测程序核算。
- hook 异常返回空结果并记录错误。评测程序应检查 error/reserved 记录，将降级运行单列，不能混报为完整 SAGE。

## 验证

```powershell
$env:PYTHONPATH='src'
python -m unittest discover -s tests -p test_addon.py
```

单元测试覆盖经验隔离、测试集禁写、恢复路径、五角色记录、未知调用不重试和安装幂等。

## 2026-11-23 官方宿主实测

`runs/addon-codex-smoke-20261123/VERIFIED.json` 保存真实 Codex CLI 0.171.0-alpha.13 的合成接入测试。
通过隔离测试目录中的原生 hook 审查界面启用扩展，没有使用 hook 信任绕过参数。
本机独立运行需 `codex --no-daemon exec ...`；`--trust` 与 `--ignore-user-config` 不兼容。
首次未加载项目钩子的模型返回 MISSING；正确加载钩子后，两次返回仅在经验库中的验证短语。
SQLite 记录了 UserPromptSubmit 路径、宿主 Solver 委托和 Stop Critic 检查。
默认规则模式未使用外挂辅助模型，不代表四个辅助角色模型调用已验证。
工具反馈实测被本机 Codex runtime provisioning 缺失阻止，Monitor 尚未获得真实执行事件。
本次仅证实经验注入及结束记录可接入官方宿主，没有运行 OSWorld GUI Benchmark，也未证明成功率提升。

后续 `FEEDBACK-VERIFIED.json` 记录了官方 npm Codex CLI 0.171.0 的 MCP 实测：
两个相同参数的合成探针调用均执行成功，Monitor 收到真实回执，第二次触发
`monitor -> planner -> solver` 恢复路径，五角色路径均在同一宿主会话中出现。
探针只返回固定测试信息并保存审计日志；测试实例仅对这个明确工具设置原生许可，未放宽其他工具权限。
Shell provisioning 问题仍存在。MCP 测试通过不代表 GUI 任务成功、模型辅助角色有效或图进化收益成立。
