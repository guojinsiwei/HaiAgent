# YZ v04：探索反馈驱动的 Harness 策略更新

本版在独立的 `yz_source` 中实现记忆管理、信息传递的有限策略搜索与跨任务继承。旧 v03、原生产 YZ 与正式运行目录保持原样。当前默认启用原生策略；实验候选需要验证记录才能晋级。

## 实现范围

记忆策略有 `native`、`condition_relevance` 两种取值。候选在原生检索得到的记忆池内，按经验条件与当前路线/界面语义的词项相关性排序，随后执行原预算筛选。保留完整条件、适用性提示、争议标记和证据引用；路线绑定与争议记录固定位置。相关性只影响显示顺序，不判定条件已经成立，也不改写经验内容或原生适用性判断。

信息策略有 `native`、`route_relevance` 两种取值。候选按当前路线相关性组织结构化历史，使低相关历史在预算裁剪时优先移出；保留当前观测和路线绑定的证据记录。所有修改局限于请求呈现，原归档仍可检索。当前/路线必要信息过长时仍记录软预算溢出，不保证长度降低。原生截图选择、角色分工、调度与验收门控保持不变。

本版共有四种策略组合，分别支持原生、记忆单项、信息单项和联合策略。候选来自预定义策略空间，生成过程不调用大模型编写新规则。它完成了持久化、提议、验证、启用、回退的工程流程；开放式规则生成、自动重写适用性逻辑留待后续实现。

## 跨任务继承如何运行

1. 每个新任务从配置载入确定的策略和内容哈希，任务期间固定；旧任务不热切换策略。
2. 控制器在成功接受 Monitor 输出后记录反馈，未知执行回执保持未知。失败/不完整执行、被拒输出、重复 E 不提供新的有效学习样本。
3. `ingest` 从快照提取任务标识、快照哈希、策略标识与聚合信号。跨任务注册表不复制答案、M/E 编号、坐标或原始经验文本。
4. 至少两个独立生产任务出现记忆使用无效信号，才提议条件相关性策略；至少两个任务出现历史裁剪/溢出信号，才提议信息策略。两者同时满足时也提出联合候选，便于消融。信号只是候选生成依据，不能证明因果收益。
5. `evaluate` 检查独立评估工件；`promote` 重新核验工件后才切换 active 版本。后续 `prepare` 使用该版本。`rollback` 可返回曾经启用过的版本，历史版本和记录保留。

候选生成只读取当前策略下的生产反馈。合成测试反馈不产生生产候选。候选记录父版本、训练任务与快照哈希；验证任务与候选及其祖先使用过的训练任务隔离。

## 命令

以下命令在本目录运行，配置输出使用新文件，不覆盖已有文件。注册表锁定当前源码哈希，源码变化后需要新建注册表并重新验证。

```powershell
node cli.mjs init --registry registry
node cli.mjs prepare --registry registry --base-config BASE.json --out SHADOW.json
node cli.mjs ingest --registry registry --snapshot RUN/controller.json --provenance production_snapshot
node cli.mjs propose --registry registry
node cli.mjs prepare --registry registry --base-config BASE.json --out CANDIDATE.json --version CANDIDATE_ID --mode enforce --evaluation yes
node cli.mjs evaluate --registry registry --report REPORT.json
node cli.mjs promote --registry registry --report-id REPORT_ID
node cli.mjs prepare --registry registry --base-config BASE.json --out NEXT_TASK.json --mode enforce
node cli.mjs rollback --registry registry --version PREVIOUS_ACTIVE_ID
node cli.mjs status --registry registry
```

`prepare` 仅导出配置，需使用本目录的 `yz_source` 启动新任务。模型、费用限制和其他原有参数原样保留，旧任务内学习与旧调度策略配置移除。`shadow` 记录候选决策但请求与原生相同；`enforce` 才实际应用策略。非 active 版本需显式 `--evaluation yes`，仅用于候选评估。关闭使用 `--mode off`，同样用于新任务。

批处理脚本可在任务结束后调用 `node cli.mjs advance --registry registry --snapshot RUN/controller.json --provenance production_snapshot`，合并反馈入库和候选生成。附加 `--report REPORT.json` 时也会验证报告，只有通过才自动晋级；无报告时只产生待评估候选。该入口可接到任务结束回调，当前未改动正式实验的启动脚本。

`--provenance production_snapshot` 是输入来源声明：只用于真实运行的控制器快照。工具校验结构与已接受事件关联，无法从 JSON 独立证明文件由真实环境生成。历史 v03 快照不带本版策略绑定，不能直接伪装成 v04 生产反馈。

## 验证门控

报告必须绑定候选、父版本和源码哈希，并提供覆盖正常/失败场景的局部配对及独立任务级配对。A/B 冻结非干预输入、模型、参数、初始截图一致；实际请求允许包含策略造成的变化。每侧保留输入、请求、原始返回、实际门控和结清账本的独立文件与 SHA-256。

每个场景质量不得下降，不允许候选错误放行，正常控制片段两侧均需正确通过。任务成功分数为原生任务门控的 0/1 结果。至少一个场景质量改善，或质量持平且合计账本成本降低至少 1%；合计成本同时不能超出报告明确填写的比例上限（1 至 1.1）。这些是首版筛选阈值，不等于统计显著性，也不代表普遍收益。

局部验证按照项目“大嗨测试”规则执行：首次需要新 GUI 动作或新观测即停止，不沿分叉轨迹继续投喂历史截图。任务级评估需要独立真实交互结果。当前 CLI 导入外部评测工件，不自动启动付费模型请求或 GUI 任务；可复用此前冻结与调用工具输出并做格式适配。字段格式见 `EVALUATION.txt`。

报告来源真实性和质量评分由评测运行器及审查者负责。注册表验证文件完整性、配对一致性和筛选规则；声明字段不能替代真实调用。单元测试中的成功晋级使用明确合成的临时工件，只证明工程流程。

## 普通测试

```powershell
New-Item -ItemType Directory -Force .test-tmp | Out-Null
$env:TEMP=(Resolve-Path .test-tmp).Path
$env:TMP=$env:TEMP
node --test tests/*.test.mjs
node --test yz_source/tests/*.test.mjs
python -B tests/bridge_smoke.py
node audit-frozen.mjs artifacts/frozen-audit-new
```

冻结审计验证真实片段上的上下文与保护约束，零模型调用，不能据此判定收益。最终本地验证结果与源码锁见 `artifacts/STATUS.json` 和 `artifacts/source-lock.json`。
