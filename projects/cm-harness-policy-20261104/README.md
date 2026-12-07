# CM 运行时策略演化开发版

本目录基于已冻结的 CM v06 创建，用于实现由任务轨迹生成、由控制器执行的记忆与信息传递策略。当前属于本地开发副本，未部署、未启动后台或付费模型；原 CM 及其真实实验记录不变。新增实现与验证范围见 `IMPLEMENTATION-PLAN.txt` 和本轮验证记录。

下文保留原 CM 的运行说明。新版本除协作经验外，还支持独立的 `execution_policy`：学习器可提出条件规则，控制器在模型调用前执行记忆排序、结构化信息保留和交接处理。规则内容参与版本哈希与发布校验，策略本身不作为解题经验正文注入。

局部对照启用此类干预时须显式配置 `intervention_scope: "execution_policy"`；默认仍按原协作经验对照检查。普通测试中的合成学习返回只验证工程链路，不能据此报告真实自进化收益。

## 原 CM：自动评测与发布

CM 是本版本的正式名称，对应原 YZ v06（内部版本号 0.6.0）。沿用原目录和源码锁，便于追溯已有测试记录；CLI 帮助中的 YZ v06 仍表示同一版本。

CM 接通任务结束学习之后的后台流程。学习器将候选写入经验库，常驻 worker 自动发现候选，运行预先确定的正常/失败局部片段及独立任务对照，收集原始返回、生产门控和账本，生成评估报告，再调用已有门控发布通过验证的版本。新 Agent 启动时加载 active；进行中的任务继续使用固定版本。

检索结合当前路线、当前界面语义与仍有效的执行反馈。历史错误在角色恢复、换帧或路线切换后退出查询，避免旧故障持续影响新决策。较长的检索信号支持词序变化和有限同义匹配；通用词单独重合不能触发召回。每次最多传递 3 条完整经验，协作上下文上限 6000 字符；接收角色继续复核适用条件，并通过结构化交接反馈给后续角色。

## 自动运行的范围

后台自行安排基线和候选两侧，交替运行顺序。局部评测支持 Planner、Monitor，使用实际控制器、原生 JSON 解析、规范化和协议修复。首次需要新 GUI 观测时结束该局部步骤。检查条件由固定测试集提供，独立于模型输出，且不输入模型。

真实局部调用前会与冻结的原始模型请求核对，保留观测同步信息与截图，只允许本次协作经验及其原生说明发生变化。缺少原请求、非干预输入不一致，或 Planner 仍需要新的 Converter 调用时，在付费前停止。

后台还会免费生成两侧的原生协作上下文，确认局部测试集中至少有一处经验内容或交接信息发生实质变化。只有版本号、曝光记录编号变化不算覆盖；删除原本会被采用的经验也算变化。没有差异时进入 `blocked_coverage`，保留候选，停止付费评测。该状态表示测试集没有覆盖候选的作用，候选质量尚未测定。逐案例上下文、哈希与判定保存在任务的 `coverage` 目录。

任务级适配器直接调用现有 OSWorld 的 Agent、环境重置和官方评分，开启真实交互需要测试集中明确的 `interaction_authorized: true`。任务评测关闭学习，防止验证数据进入候选经验。分数由官方任务评分决定，DONE 不等于成功。两侧初始截图、模型和非干预配置必须一致。

任务启动会通过纯截图观测等待非黑且稳定的桌面；原始 reset 图、就绪图和实际进入模型的首帧分别归档。默认最多等待 90 秒，超时不调用模型。本轮独立环境使用相同的时钟初始化，保持完整初图哈希一致。

自动发布沿用严格门控：局部正常与失败片段、独立任务评估、训练任务隔离、工件完整性、无质量回退及明确的质量或费用收益。运行器输出与门控字段不完整时不发布。没有需要人工填写的中间评估报告。

后台不会临时从任务轨迹中编造“正确答案”当评估标准。启用前需要指定真实冻结输入、预先检查过的局部断言，以及可独立重置的任务评测环境。这是一次性的评测集与资源配置；后续候选自动处理。

## 持久化与中断处理

每个工作目录保存队列、候选与父版本、测试集和输入文件哈希、源码版本、逐侧执行状态、预算和生成的报告。一次只运行一个 worker，防止重复消费同一候选。

每侧调用前预留费用，账本结清后按实际费用扣除。全局预算和最大候选数量跨重启保留。进程中断且账本未能确认时保留整笔预留，不自动重试付费调用。配置、源码或测试输入变化会阻止继续运行；需要重新检查并使用新的工作目录。

发布前再次检查父版本和全部工件。父版本已经变化的候选标记为过期；发布成功后进程中断的情况通过经验库发布历史恢复，不再次运行评测。正常停止会等待当前侧调用结束，再停止派发。

## 一次配置，持续运行

使用本目录的完整代码（包含 `cli.mjs`、`lib` 和 `yz_source`）。服务器需要原 YZ Python 依赖、Node，以及任务级评测所需的 OSWorld 环境。v05 保留为已测试的历史副本。

先建立 CM 经验库，再准备后台设置。`config/background.example.json` 与 `config/suite.example.json` 展示字段，里面的 `/ABS/...` 必须换成真实路径。示例默认 `allow_live: false`，不授权模型调用和 GUI 任务。

```text
node cli.mjs init --registry /ABS/experience-registry
node cli.mjs background-init --settings /ABS/settings.json --config /ABS/background.json
node cli.mjs background-start --config /ABS/background.json
node cli.mjs background-status --config /ABS/background.json
node cli.mjs background-stop --config /ABS/background.json
```

`background-start` 启动独立后台进程，Windows 下隐藏窗口。状态中可以查看任务、费用和发布情况；stdout/stderr 日志位于设置的 workspace。停止只发出协作停止请求，不直接杀死正在计费的模型调用。

也可交给服务器服务管理器保持运行：

```text
node background.mjs --config /ABS/background.json
node background.mjs --config /ABS/background.json --once yes
```

服务运行后，解题配置使用同一个经验库，并启用任务结束学习：

```text
node cli.mjs prepare --registry /ABS/experience-registry --base-config BASE.json --out NEXT.json --mode enforce --learn yes
```

候选写入后无需手动 enqueue、evaluate 或 promote。CLI 中的旧命令保留用于审查、调试与回退。解题预算与后台评测预算分别配置，后台预算不从历史实验金额推断。

任务结束学习遇到格式、长度或引用错误时，最多追加一次实际模型请求修复，使用原预算和账本，保留两次原始请求与返回。已有失败记录可通过 `repair_failed_learning` 显式恢复这一次修复；只有原调用全部结清、原始返回可核实且没有修复标记时才允许继续。候选仍须通过原生来源校验和独立评测。

## 测试集约定

局部 fixture 至少包含 controller.json、config.json、frames 下需要的图片和 freeze.json。freeze.json 的 files 字段保存文件字节 SHA-256。`task_id` 必须与冻结控制器一致。`expect.checks` 是预先确定的输出或状态检查，path 只能以 answer. 或 state. 开头；例如 Monitor 正确辨认停滞，或 Planner 选择已证实的恢复类型。检查内容不能只看模型声称成功。

任务用 task_file、config_file 和 environment 指定独立任务及重置环境。使用与正在解题的任务隔离的环境，避免评测重置影响当前任务。

现有大嗨测试规则继续适用。局部评测与完整任务评测是两个明确的阶段：前者不执行 GUI，后者必须在测试集中明确授权并使用独立环境。自动服务不会把局部正确当作整题通过。

## 验证

普通测试使用合成模型和临时经验库，验证队列、真实子进程调用、评测工件生成、门控、发布、新任务读取和故障恢复。合成工件只用于测试；生产适配器标记合成调用，原门控拒绝以此发布。真实部署仍需要配置上述独立评测集和预算。

```text
node --test tests/*.test.mjs
node --test yz_source/tests/*.test.mjs
python -B -m unittest discover -s tests -p "test_*.py"
```

Windows 本地测试需把 TEMP/TMP 指向本目录 .test-tmp。最新验证结果与实际启用状态记录在 artifacts/STATUS.json。

首轮真实接入完成了经验提炼、候选入库和后台自动发现，但现有严格等价的局部测试入口没有覆盖这批候选。最终 worker 已验证自动进入 `blocked_coverage`，没有发布新经验，完整任务收益尚未验证。该轮原始工件和结算结果位于相邻的 `cm-live-validation-20261103`，后续验证应补充对应适用情境的真实冻结入口。
