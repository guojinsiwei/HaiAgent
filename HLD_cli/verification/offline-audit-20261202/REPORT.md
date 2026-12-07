# V7 CLI 候选离线验收：未通过

验收日期：2026-12-02。范围为 HLD_cli 的 VLAA-GUI 风格 CLI Critic、验收缓存、Recuris 风格角色请求和 Solver 面板精简。本轮远程模型调用 0、API 请求 0、TB2 解题启动 0；没有修改算法源文件，也没有部署实验。新增可复现验收脚本与本报告。

## 结论

候选已具备真实完成回调接入、共享计数、成功/拒绝结果缓存，以及有效的部分上下文压缩。它目前不满足部署验收要求：新 Critic 分支绕过了原有完成审查的缺口约束与重复提交恢复，存在误验和重复调用风险。此前六个小样例和成功回调的覆盖不足，遗漏了这些控制流程问题。

## 方法与结果

- 原有定向回归：28/28 通过，包括真实本地 Python 检查、实际 HLD 完成回调、共享请求计数、缓存、证据与状态回归。
- 原有六个离线探针：6/6 通过。执行本地 Python 检查；模型判断采用确定性预设回复。这些结果验证协议控制，不衡量模型语义判断能力。
- 新增验收：16 项，9 通过、7 失败。使用真实本地 Node 子进程验证保存文件，通过 FullTask.observe 建立回执，进入实际完成回调、Monitor、Advisor 和历史读取入口。模型端使用确定性故障注入，包含错误接受、错误协议与正常拒绝，所有请求为本地 fixture。
- 完整旧测试差分：基线 384 项（348 通过、34 失败、2 跳过）；候选 390 项（354 通过、34 失败、2 跳过）。失败名称归一化后相同，未新增失败。该组大回归显式关闭候选开关，候选自身的完成回调测试独立打开开关；新分支的边界由上述 16 项另行验收。因此旧测试的差分相同不能替代候选模式验收。

环境：Node v25.9.0，Python 3.12.14。最初 PATH 中无 Python，完成回调检查无法执行；找到本机现存 Python 后重新运行并通过。未安装依赖。历史报告中的不同通过数来自不同运行环境与执行情况，不作为算法修复证据。

基线 full-integration SHA256 为 `254de040efb63c4ed941b592808d4ad60ffc282ac20fb9ad072e2b2c5df3b448`，与冻结 V7 一致。候选六个相关源文件哈希保存在 acceptance.json。

## 已复现的问题

### 1. 未知指纹可以被接受（P1）

`src/cli-critic.mjs:9` 仅排除精确字符串 `unknown`，`unknown:incomplete_workspace_observation` 会被判为 current。传入该状态和对应回执后，注入的 complete=true 被接受。真实 fingerprint 在工作区超出观测字节/文件上限、含符号链接等情况下返回该前缀。无法证明当前状态一致的回执不应承担完成证明。

建议复用已有 knownState/已知指纹判断，并在未知时请求针对交付物的实际检查；保留继续解题能力。

### 2. 完成回调绕过未解决缺口及待验子目标（P1，两个失败用例）

`src/full-integration.mjs:386` 至 `:393` 的新分支收到 complete=true 即直接写 completed_publicly。任务明确要求第二个输出，账本仍有 open gap 或其子目标仍 pending 时，注入的错误接受仍然放行。模型输入也没有携带这些现存缺口和子目标状态。

建议在简洁 Critic 协议之外保留已有控制层约束：把当前缺口/待验目标传入，并依据实际当前回执处理证明；模型判断不能直接覆盖仍未解除的义务。

### 3. 重新拒绝后仍保留完成状态（P1）

同一真实回调先接受保存 sum=6 的文件，随后把文件改为 sum=5，旧回执失效、新审查拒绝；ledger.status 仍为 completed_publicly。回调有继续解题的 steer，账本却显示已完成，两者不一致。

建议拒绝及证明失效时恢复 repair_pending，并同步 Critic 证明和账本状态。

### 4. 同一无效回复反复付出 Critic 请求（P1）

对同一状态连续十次提交完成意图，模型 fixture 每次返回畸形 JSON，实际记录十次 Critic 请求和十次 steer。无效结果不进缓存，新分支也未经过原有重复审查准入/恢复流程。这里的十次是本地 fixture 请求，无收费请求。

建议复用原有审查恢复机制；暂时无效的审查应引导一次实际检查/修复或语义换路，新的证据或状态允许再次验收，避免同一输入盲重试。

### 5. 缓存拒绝没有解除 Solver 的重复提交循环（P1）

对同一正常拒绝连续提交十次，Critic fixture 调用一次，其余命中缓存，但仍生成十次相同 steer；reviewRecovery 为空，无完成审查恢复事件。缓存省下 Critic 请求，仍可能持续消耗 Solver 轮次。

建议把缓存拒绝接回已有重复完成意图检测和语义恢复；继续给可执行检查/修复方向，不通过新增早停规则结束任务。

### 6. 新增精简对真实 Monitor 请求无效果（P2）

`compactRolePayload` 只有收到 panel 才精简。实际 Monitor 调用没有 panel，开关前后请求 JSON 均为 1866 字符且完全相同。旧单元测试手工为 Monitor 构造了 panel，没有覆盖生产入口。该发现仅表示本次新增精简未进一步缩小 Monitor；原有入口本身已提取和截断证据。

建议以实际入口的 payload 为准精简，并保留原始任务、当前证据和语义方向。不要把手工大对象缩短的比例当作生产效果。

## 已证明有效的改动

| 实际入口与同一组本地状态 | 默认字符数 | 候选字符数 | 变化 |
|---|---:|---:|---:|
| Solver 状态面板 | 23705 | 7818 | -67.02% |
| Advisor 请求 JSON | 24278 | 1226 | -94.95% |
| Monitor 请求 JSON | 1866 | 1866 | 0% |

这些为单组状态的字符测量，不代表整题 Token 收益。Solver 精简后，全部 15 条未解决事项仍在保留状态中，通过 kz_history 分页可完整读回；Advisor 的原始任务与触发失败回执在开关前后保持相同。成功/正常拒绝缓存、任务/状态/证据变更失效、虚构证据 ID 拒绝、失败/不完整/未执行回执拒绝、2048 输出预算和共享请求计数均有通过用例。

## 后续优先级

优先恢复完成审查的状态一致性和缺口约束，修复未知状态判断，再把新 Critic 接回已有重复审查与语义恢复。Monitor 精简以真实入口为依据。修复后重跑本目录的失败用例，保留当前失败记录，验收通过后再讨论付费解题对照。

复现命令（HLD_cli 目录）：

```text
node scripts/offline-acceptance.mjs
node --test tests/cli-critic.test.mjs tests/cli-hook.test.mjs tests/full.test.mjs
node scripts/probe-critic.mjs
node scripts/offline-regression.mjs
```

旧 Python 探针与旧测试需要 PATH 中存在 Python；本轮使用本机现存的 `projects/gui-methods-3x80-20261026/.venv/Scripts/python.exe`。离线执行时明确设置 HLD_PAID_HOOK=0，不带 --paid 参数。

证据文件：acceptance.json、acceptance-console.txt、targeted-suite.txt、offline-probes.json、suite-comparison.json、baseline-suite.txt、candidate-suite.txt。
