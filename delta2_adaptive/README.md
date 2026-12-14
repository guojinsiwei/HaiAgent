# Delta2 Adaptive

这是冻结 Delta 的语义路线复查实验。终端工具的执行回执由 Delta 整理成结构化上下文，新策略根据当前路线最近的回执决定是否调用已有的规划器。规划器可以保留路线，也可以选择另一条路线。复查本身不会结束求解。

### v5 用历史回读决定何时复核路线

v4 从实际执行回执中寻找重复操作。求解模型用 `kz_history` 反复查看同一段输出时，原生命令计数保持不变。v5 在固定 v2 的基础上独立评估这个缺口，保留 Planner 和 Critic，关闭 Monitor。

同一路线、同一工作区内，记录最近 12 次连续历史读取的编号、偏移量和页面摘要。首次看到一页不计重复，连续回读旧页才累计次数，同一模型回复批量发出的读取最多计一次。新增内容、另一类工具或工作区变化会打断连续计数。后台作业尚未结束、已有其他复核、请求预算只够下一次求解时，不追加复核。

达到门槛后，Planner 复核当前路线，明确下一步可以获得什么新信息。保留原路线与切换路线都允许。求解模型执行新的路线动作后，面板撤下这次建议。连续翻页无法反复消耗 Planner 请求。原有的预算、执行次数、验收流程和早停条件保持不变。

在 `paired-study.json` 登记 `policyFamily` 为 `history-v5`，用 `develop-no-monitor` 比较固定 v2、`history3` 和 `history5`。门槛由开发题的完整实验选出。运行 `node evolution/fit-no-monitor.mjs CAMPAIGN OUTPUT`，只有实际复核并选择了路线的题能支持新策略。候选须保住固定组过题，至少两题支持，逐题剔除后仍有收益。没有通过审核的候选时沿用 v2。独立留出评估使用 `evolved-no-monitor` 和 `evolution/evaluate-no-monitor.mjs`，需要可读取原始开发目录和 `evolution/history-exposure.json`。打包时包含完整的 src、scripts 和 evolution 目录。

逐题记录复核机会、Planner 完整响应、采纳决策与换路次数。`historyFollowups` 还记录采纳后的第一个工具、继续重复读取的次数及同一轮路线内第一条完成的原生命令回执。复核后原路继续也可以有帮助，实际收益需要结合官方分和物理 Token 判断。

[12 月 13 日真实轨迹回放与复现方法](../experiment_records/tb2-delta2-history-v5-20261213/README.md)

### v4 在无 Monitor 的架构中学习复核时机

可学习的决策是当前路线值得继续深入，还是现在就请 Planner 比较其他路线。贡献一提供工作区变化、读取内容、公开检查和路线状态。贡献二从开发任务中选择复核策略，跨任务保留的内容只有策略参数。Planner 负责是否换路，Critic 继续负责验收。复核不会直接终止任务。冻结 Delta 保持原样。

每次只改变一种行为。`read2` 和 `read3` 分别在连续 2 次或 3 次读回旧内容时请求复核，要求至少两个不同的读取操作、完整回执、内容相同且工作区未变。`check2` 只在同一工作区重复执行同一实质检查、确认失败一致时复核。两次检查之间只允许可确认的只读操作。单次找不到命令不会触发新增规则。三者都保留固定 v2 的进展判断、路线复核窗口和原有硬触发条件。

在 `paired-study.json` 中登记 `policyFamily` 为 `independent-v4`，开发模式 `develop-no-monitor` 会生成固定 v2 和三个单项候选。完整实测用 `node evolution/fit-no-monitor.mjs CAMPAIGN OUTPUT` 选择。保护已通过题的优先级最高。收益须来自真正改变了复核时机的题，去掉任一道支持题后仍然成立。通过题数持平时，触发题总量和其中共同通过题的 Token 都要降低。候选只在对应 Planner 请求完成后获得干预计数。验证模式 `evolved-no-monitor` 重新核对源码、选策依据和独立题单。无候选达标时保留固定 v2。

离线重放只统计历史路线首次分歧前的可比信息。历史 Monitor 参与过的分叉仅用于筛选。下列命令在本目录运行，前两项从 surf3 只读导出已登记日志，最后一项产生优先补测的决策点。全部命令都不发起模型请求。

```sh
out=../experiment_records/tb2-delta2-v4-offline-20261213
python -B evolution/replay-development.py v4 "$out/development"
python -B verification/replay-v4.py
node evolution/next-forks.mjs "$out"
```

[离线核验与候选卡点](../experiment_records/tb2-delta2-v4-offline-20261213/README.md)

### v3 的历史实验

无 Monitor 实验保留原 Planner、Critic 和结构化上下文，两组使用同一份求解器。开发阶段以版本 2 的固定策略为对照，比较两个版本 3 候选。候选从当前路线已经执行的动作和工具回执判断是否值得提前复核，分别在第 4 步或第 8 步开始具备提前复核的资格。实际调用 Planner 后，Planner 可以选择继续当前路线。试次从干净环境开始，任务之间只传递选定的策略参数。

开发反馈来自两种实验。`evolution/fork-selection.mjs` 对同一卡点分别继续或复核的历史分支计算候选策略会选中哪一条，再比较相应分支的官方得分和用量。`evolution/fit-no-monitor.mjs` 支持在完整开发题上用三臂实测做选择。两者优先保住已有通过题，执行时机出现差异的开发题才可用于支持升级。候选冻结后，在独立题单上与固定策略重新配对；选回固定策略时无需重复跑相同配置。

12 月 13 日的实验采用历史分支做选择，完整开发记录、策略哈希和 8 道独立验证题见[实验目录](../experiment_records/tb2-delta2-nomonitor-evolution-20261213/)。候选可以在实际操作受阻时请求复核，也能识别同一工作区里重复读取多页旧内容的循环。验证时统计这些区别有没有真正触发 Planner 调用，以及这类调用对应的整题成功率与用量。

这轮复盘发现，当时唯一有正收益的开发样本触发了重复读取规则，同时获准上线的单次操作失败规则没有独立的开发支持。现在选择器按每条启用规则分别核算：开发题上须有可单独归因的观察，逐一移去其中任一道题后仍能看到成功率收益，或在通过数相同的情况下节省 Token；候选整体还须保住原来能过的题。两条规则同时触发的整题成绩单列，不能当成两份独立支持。部署入口从开发记录重新计算选择。用原来的 9 个有效分叉重新选择，结果是保留固定策略。[开发集复核结果](../experiment_records/tb2-delta2-nomonitor-evolution-20261213/promotion-reaudit.json)

0.3.0 启用版本 2 策略时，也读取规划器已为当前路线写下的进展条件和放弃条件。若路线要求做实测，工作区却一直没有变化，Agent 来回读取多处已经看过的相同内容，宿主可以提前请求普通复查。新页、新内容或不完整回执都会中断重复计数。对于进展，宿主可核对已登记的公开检查，或使用现有 Monitor 引用的测量。数值必须能追溯到同一次真实运行，并与路线所指的指标、方向和数据范围相符。核对通过后，原阈值也决定这份进展最多还能为后续多少次只读动作提供依据。版本 1 策略仍可复现旧时机。

## 运行

插件入口为 `src/plugin.mjs`，宿主使用 Delta 的 DSH 配置并启用完整语义规划。三个实验组采用同一份插件、模型与计费适配器。各组从空任务状态开始，使用普通规划流程。

| 实验组 | 宿主传入的配置 |
| --- | --- |
| 原始复查时机 | 省略 `deltaReviewPolicy` 和 `DELTA_REVIEW_POLICY`。按 Delta 的路线窗口复查。 |
| 固定策略 | `deltaReviewPolicy` 指向运行容器内只读挂载的 `policies/fixed.json` 的绝对路径。默认阈值为 3。 |
| 自适应策略 | 同一配置项指向开发集选出的 `adaptive.json`。 |

也可用 `DELTA_REVIEW_POLICY` 传入策略文件的绝对路径。策略文件放在题目工作区之外。对照实验均使用空的种子工作流，保留 Delta 原有 Monitor、Critic 和强制处理故障的触发条件。每个试次的宿主同时设置 `DELTA2_TASK_ID` 和 `DELTA2_VALIDATION_ID`。这两个字段用于核对来源和划分，求解器的策略只包含版本号和复查阈值。

两次执行的测试范围和用例数一致时，失败数减少可以推迟复查。预先登记的同一项公开检查从失败转为通过，也算进展。连续遇到相同失败，或者发现明确故障后只读排查了若干步，可以提前请规划器复查路线。写入、工作区变化或工具仍在运行时，旧观测失效。即使仍有进展，动作数达到原窗口的两倍时也会请求复查。

## 在开发集选择时机

使用 `node evolution/timing-study.mjs init roster.json study-dir` 登记题单。题单中的 `development`、`heldout` 为任务 ID 数组，还可用 `previouslyExposed` 补充已看过的题目。程序将本项目诊断过的题一并排除在留出集之外。宿主在开发集上分别使用生成的 `early.json`、`fixed.json`、`late.json`，对应阈值 2、3、5。开发试次使用登记文件的 `studyId` 作为 `DELTA2_VALIDATION_ID`。

拿到开发集正式结果后，运行 `node evolution/timing-study.mjs fit study-dir development-trials.json`。索引文件先按任务 ID 分组，每组以实验组名为键、Harbor 试次目录为值。目录中须有 `result.json`、官方 verifier 回执及 agent 的原始日志。开发分组名为 `early`、`fixed`、`late`。选择时优先比较官方通过题数，通过数相同时比较总 Token。要替换固定策略，还需在复查时机实际发生变化的题上看到对应收益。相同时保留固定规则。输出 `selection.json` 和只含可执行参数的 `adaptive.json`。

留出集使用冻结后的 `selectionId` 绑定试次，组名为 `native`、`fixed`、`adaptive`。运行 `node evolution/timing-study.mjs evaluate study-dir heldout-trials.json`，可同时查看通过数、逐题得失、总 Token、共同通过题的 Token，以及复查时机实际发生变化的题。该 CLI 读取当前 Harbor/Responses 实验宿主的回执，模型请求由宿主发起。

## 离线验证

在 surf3 上，`scripts/stage-tb2.py` 可基于现有 GPT-6.2-Sol 宿主创建独立的 Harbor 批次。将当前项目和登记好的 study 目录同步到服务器，使用最近 8 题宿主的 venv 解释器执行下面的命令。最后的 `--check-only` 会在临时目录完成组装，并核对实际 Docker 镜像、官方题目、verifier 缓存、求解源码和宿主配置。去掉该参数会保存新批次。这里只准备宿主，付费启动沿用新目录的 `dispatch.py launch`，开跑前需核实当前实验线路。

```sh
host=/mnt/data3/surf3/tb2-gpt62sol-delta-delta2-paired8-20261212
"$host/venv/bin/python" -B scripts/stage-tb2.py study-dir /mnt/data3/surf3/tb2-review-pilot \
  --mode diagnostic --task-cache /mnt/data3/surf3/tb2-gpt-delta-surf3-1207 --check-only
```

`diagnostic` 在开发题上比较原生和固定复查，`development` 运行 2、3、5 三个阈值，`heldout` 读取冻结的选择并运行原生、固定和自适应三组。所有组共用一份求解器和计费接口。每个试次的正式入口预检会核对实际加载的策略、题号、源码及登记 ID。

在本工作区的这个目录执行 `npm test` 运行时机策略、开发集选择及基线一致性测试。执行 `npm run test:delta` 运行继承的行为回归。历史回放只使用冻结 Delta 在决定当时已收到的工具记录。它可以检验同一时刻的复查决定是否变化，整题官方得分和 Token 用量需要通过配对运行测量。详见[回放程序](verification/timing-replay.mjs)和[逐题结果](verification/timing-replay-result.json)。

首次诊断覆盖 26 道历史 GPT-6.2-Sol 题的 808 个决策点，追加的 8 道历史 GPT-6.1-Sol 题有 231 个决策点。原生时机在两批中均与历史记录吻合。阈值 2 和 3 都只在 `circuit-fibsqrt` 的第一条路线上提前提出了一次复查，阈值 5 的决定均与原版一致。回放中没有出现推迟复查。旧轨迹缺少新版记录的逐项公开检查结果，这条进展信号目前只通过了本地集成测试。以上任务已标作历史曝光。详见[追加 8 题的逐题结果](verification/timing-replay-additional.json)。

版本 2 复用了上述 34 份日志。单独盲审的 60 个原生周期窗口中，6 个有依据继续当前路线，4 个值得复查，50 个仅凭脱敏记录难以判断。默认阈值下，版本 1 在该批历史上提前复查 1 次，版本 2 提前复查 5 次。增加的 4 次均来自 `tune-mjcf` 的不同路线复查区间。每个区间只计第一次偏离，后续决定须有真实续跑才能观察。两版均未观测到延后复查。历史 Monitor 没有填写新版的路线测量字段。详见[盲审与逐窗口记录](verification/route-window-audit.md)和[逐策略回放](verification/route-condition-replay.json)。

这轮诊断选择 `tune-mjcf` 和 `pytorch-model-recovery`，分别覆盖反复读取和已取得可测进展的路线。这两题已参与开发分析。每题比较同一 0.3.0 插件上的原生时机与版本 2 固定阈值 3。四个试次完成后，可在具有原始宿主回执的机器运行 `node evolution/timing-study.mjs diagnose study-dir diagnostic-trials.json` 汇总官方通过数、总 Token、共同通过题用量及复查差异。自适应阈值仍需用独立的开发三组试次选择。
