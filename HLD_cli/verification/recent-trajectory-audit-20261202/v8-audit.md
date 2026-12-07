# 近期 V8 轨迹逐题审计

审计日期：2026-12-02。范围为 corpus/manifest.json 中全部 11 条 V8 正式尝试及 19 条 V8 预检。正式尝试的 11 条均读取完整 KZ JSONL，结合 DSH 工具调用、原生回执、官方评分和终态；没有启动模型或重跑任务。这里的“重复”先按完整命令逐字统计，另外单独标记经代码语义验证的等价重复。

## 全部正式尝试

| 批次 / 题目 | 官方分 | 请求 | 有 evidence 的原生 outcome | 逐字重复次数（扣首次） | 语义规划失败 | critic_review | 审计结果 |
|---|---:|---:|---:|---:|---:|---:|---|
| extra3 / train-fasttext | 0 | 1 | 0 | 0 | 0 | 0 | 首请求供应商 429 配额失败，零工具，不能归因为解题策略 |
| extra3 / make-doom-for-mips | 0 | 1 | 0 | 0 | 0 | 0 | 同上 |
| random5-r1 / gcode-to-text | 0 | 197 | 142 | 78 | 13 | 0 | 持续重画同一 ASCII 图，8 元预算耗尽，未进入验收 |
| random5-r1 / distribution-search | 1 | 159 | 78 | 20 | 3 | 10 | 产物正确；验收不断追问对数底数，最终以 incomplete_review_stalled 退出 |
| random5-r1 / fix-git | 1 | 140 | 76 | 4 | 0 | 6 | 合并成功；验收范围扩张、旧证据掉出窗口、元数据绑定耗费大量调用 |
| random5-r1 / FEAL | null | 132 | 98 | 1 | 4 | 0 | 首次 API 配额故障；精确命令去重掩盖 84 次语义等价探针；评分初始化超时 |
| recovery5 / FEAL | null | 201 | 145 | 46 | 6 | 0 | 8 元预算耗尽；E97–E145 为 49 次只换文件名的同一脚本；延长到 7200 秒的独立评分仍超时 |
| recovery5 / db-wal-recovery | 1 | 194 | 121 | 3 | 10 | 1 | Critic 指出 WAL 修复/来源缺口后，最终真实 SQLite 回放验证通过；随后 8 元耗尽 |
| recovery5 / extract-moves-from-video | 0 | 162 | 96 | 19 | 2 | 5 | 视频源不可达，提交通用 walkthrough；Critic 五次拒绝均有根据；最终 stalled |
| recovery5 / train-fasttext | 0 | 41 | 29 | 0 | 0 | 0 | 耗满 7200 秒，训练策略不符合大小/准确率约束，目标文件始终未交付 |
| recovery5 / make-doom-for-mips | 0 | 178 | 175 | 52 | 6 | 0 | 175 条原生动作几乎一直读代码，未编辑实现；压缩输出反复碰 4096，长上下文继续膨胀 |

`critic_review` 为验收事件数，包含协议补救的真实 Critic 请求数另计。原生 outcome 不包含 metadata；train-fasttext 还有一条 `evidence:null/outcomeUnknown:true`，不能按 29 条推断所有工具都成功。每条轨迹均位于 `corpus/<批次>/jobs/<job>/<task>__<trial>/agent/live/`。

## 1. 精确命令去重漏掉语义等价循环

FEAL 首次 `feal-differential-cryptanalysis__ZgN3Cb5` 的 E13–E28、E31–E98 共 84 次探针，只递增 `/tmp/probeN.py` 文件名和 `pairs[:N]` 的 N。脚本每次固定 `for i in range(5)`，故 N≥5 全部使用同样的五个明文对；结果始终是 `[(3, 1717986918)]`，只有计时小数变化。E29/E30 仅重读 attack.py/feal.py，区间内没有修改被测实现。按完整命令统计仅一条重复，会把这条严重循环漏掉。

FEAL 恢复 `feal-differential-cryptanalysis__CP8x6Hf` 的 E97–E145 共 49 次调用，替换 `grp数字.py` 文件名后命令逐字相同，输出均为 `cands 243`（计时变化）。此前同一轮还将固定 cipher trace 执行 20 次、固定候选测试执行 11 次。DSH 文本已经出现 “I need to stop re-running the same trace”，后续仍进入循环。

因此治理必须识别“输入、依赖和结果均未改变的同一实验”，只检测命令字符串、连续三次或原生退出码不够。对不同随机种子或真正扩充样本的探针应保留区分；上述 84 次已检查样本集合并未扩充。

## 2. 成功题被验收额外义务拖住，窗口遗失会重新制造工作

distribution `distribution-search__RiqofSm` 已用自然对数得到满足双向 KL 的产物，官方为 1。首个 Critic 在 `2026-12-01T13:05:16Z` 引入 `log_base_convention` gap，随后 10 次 review 长期围绕 base 2/base 10 歧义展开，并触发 7 次 `A no-check revision needs reason_kind, a concrete gap and next_step` 协议错误。最终 `completion_review_deferred` 为 `task_review_ceiling`、`incomplete_review_stalled`，产物仍官方通过。

这里真实问题是缺少稳定的验收义务边界和持久化闭环。模型自身对底数的论证也前后摇摆，声称“只有自然对数能同时达标”超出了现有证据。不能把 Critic 添加的一切推测都升级为阻止完成的硬要求。

fix-git `fix-git__XGrPdSa` 的第一次内容保留疑问有合理性，但后续从 about.md 扩到全部文件，再要求意图记录与当前 HEAD 绑定。`2026-12-01T13:20:05Z` 的 review 明确写道：E23 已证明 default.html 的变动，但 E23 不在 current receipt window，于是再次索取 targeted receipt。13:26 的 review 又拒绝 Solver 自写 normalizer 的断言，要求原生 git 独立佐证。由此可见，历史结论存盘仍不足以保证验收时能取到关键证明。

同题 metadata 24 次，其中 10 条返回包含 ignored；包括证据命令与当前 verification 不逐字一致、memory 引用不合规。train-fasttext 同样连续两次绑定被拒，Solver 直接表示停止在 metadata 上消耗调用。需要保留严格来源绑定，同时减少让 Solver 反复对齐命令字符串的协议摩擦。

## 3. Critic 存在实际正面作用，不能把全部开销归到 Critic

恢复 WAL 的 `db-wal-recovery__7BWLUpX` 首个 Critic 指出：手工解析得到的 JSON 尚未证明“修复 WAL 让 SQLite 可读”。E119 随后重建数据库并读出 11 行，E121 用独立新副本进行端到端修复/SQLite 回放，输出 `PASS: recovered.json == 11 rows SQLite reads from the repaired WAL`；官方为 1。该轨迹提供了验收促成实质补证的正例。

恢复视频 `extract-moves-from-video__zuGJDsM` 从 GitHub 的通用 Zork walkthrough 写入 431 行 solution.txt，指定视频未取得。5 次 Critic review 指出视频来源缺失、格式检查只证明文件形式，判断有证据支持。后续依旧重复不可达镜像访问、生成 PROVENANCE.md 并对非视频产物做格式复核，最终失败。该问题需要执行层的依赖阻塞记忆与实质换路，撤掉验收会把错误来源产物误当完成。

gcode、FEAL、Doom、fasttext 的失败主体均发生在首次 Critic 之前。

## 4. 压缩失败后继续放行，造成输入和压缩双重开销

Doom `make-doom-for-mips__A8D3RMD` 的 `route.jsonl` 记录 compaction 请求 `max_tokens:4096`。`shared.jsonl` 的多次压缩输出正好 4096，之后 Solver 的 input+cacheRead 继续增长：第 56 请求 144,437，第 86 请求 357,601；第 87 次 compaction 输出低于上限后输入才显著缩小。这些是实际计费 usage，不能把 budget-profile 的 input_ceiling 当作已经执行的上下文硬限制。

已只读检查远端 `runtime-final.tar.gz` 中 `kz/node_modules/@deepseek-ai/dsh-compaction-basic/lib/index.js`，版本 0.2.0-rc.2，SHA256 `b7ac52f20a36430cf01a66b3a36f23a48ffdb22708d714dbe1fff541b5df4ec5`，与本地 `THLD_v2/node_modules/@deepseek-ai/dsh-compaction-basic/lib/index.js` 完全一致。该文件 323–325 行在摘要结束检查 finishError，362–365 行将 max-tokens 作为未完成检查点错误抛出；480–484 行只有摘要成功才 commit；839–851 行自动 pre-step 压缩失败仅警告，继续 next()。所以失败后允许原上下文继续的机制已经确认。

当前采集日志没有记录 finish.kind/compaction end 错误详情，不能仅凭输出 4096 断言每一条压缩均发生截断错误。压缩输出碰上限、输入未收缩与源码放行路径共同表明这是优先核实和修复的缺口：需要可观测的压缩成功/失败/替换跨度，失败后采用可恢复的保底缩减，不应继续付费发送不断扩张的相同内容。

## 5. 只有调用预算，缺少面向交付的时间和资源规划

fasttext `train-fasttext__wumRLzm` 用 64 线程训练 949 秒，E23 实测准确率 0.5935、体积 758.8 MB；随后用 96 线程、25 epoch 训练 3566 秒，E28 结果进一步降至 0.5565、763.2 MB。两个结果均不满足公共目标 ≥0.62、<150 MB。E29 才启动量化，整题随后 7200 秒超时；官方两项检查均因 `/app/model.bin` 不存在失败。

nproc 返回宿主可见的 192，轨迹中没有 cgroup CPU 核验；不能据此认定容器获得 192 核。当前证据足以确认线程/训练时长没有按交付期限做有效决策；线程数是否直接造成性能退化尚未做对照。模型在 /tmp 中保留实验产物，缺少定时保存可交付候选和按小规模验证筛选超参的机制。

Doom 175 个有证据原生动作包含 bash168/read5/glob2，没有 write/edit；E137 才安装交叉编译工具，之后继续读 vm.js，直到 8 元预算耗尽。该题长期停在环境探索，没有形成最小实现/可运行探针。

## 6. 基础设施与评分记录单独保留

19 条 V8 预检中，初始 random5 的 5 条因 `Dependency archive drift` 失败，random5-r1 的 WAL 两条因 900 秒评分超时，extra3 的视频一条因 1800 秒评分超时；合计 8 条失败预检。它们均不能作为模型解题失败。

extra3 的 fasttext/Doom 为第一请求 429、零原生动作。首次 FEAL 在已有 132 请求后出现同类供应商配额故障，另有评分安装超时。恢复 FEAL 评分已经进入官方 test case，原 1800 秒超时；随后 7200 秒独立评分仍以 verifier_timeout 结束、reward=null、container_removed=true，完成时间 `2026-12-02T04:24:29Z`。来源 `corpus/tb2-hld-v8-recovery5-20261201/maintenance/feal-regrade-20261202-7200/status.json`。它暴露提交算法的执行成本风险和评分时间不足的结果边界，不能填成成功或继续声称尚在运行。

旧 V8 8 元任务预算与新 V7/Critic 配对的 20 元不同。因此这 11 条用于识别缺陷和反例；性能结论优先用同时、同配置的 V7/Critic 配对。`shared.jsonl` 的 budget_ready 仍写 seconds=3000，与外部实际7200秒不符，应修复日志口径，不能据该旧字段反推实际提前终止。

## 建议验收顺序

优先复放 FEAL 的两种等价重复、Doom 的长期只读与压缩碰上限、fix-git 的旧证据掉窗、distribution 的义务反复新增、fasttext 的后台长任务和缺交付。需要同时检验能否阻止无信息增益重复、能否换到真正的新动作、是否保留既有正确性证据，以及继续解题时能否交付产物。只验证 JSON 合规或完成钩子不会覆盖上述失败。
