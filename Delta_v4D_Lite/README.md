# Delta v4D Lite · 4.1.1-rc.1

从 `delta-v4d-rc1` 独立分支，保留 v4D 的规划、分支抽样、目标管理、换路、Monitor、Critic 以及原预算。运行时继续使用协议 3、`routeDiversity: true`、独立 `branchSeed` 和原 DSH 宿主。版本标识已更新，请使用新会话和新审计目录。关闭 `routeDiversity` 时沿用 v4 行为。

### Solver 的历史视图

每步在回执确认之后、生成新面板之前调用 `foldDeliveredPanels`。将已经读完的状态更新合并到最后一条已确认的面板，保留该分支的档案范围声明，旧位置留下短标记。此时有一份完整状态，下一条消息仍走原增量编码。原始事件和终端回执保留在本地，旧回执仍可通过 `kz_history` 调取。每次折叠在审计日志中记录折叠条数和减少的字符数。

遇到未读回执、确认中断、锚点缺失、来源不明确或无法缩短文本时跳过折叠。继承自父会话的记录不改动。原有压缩重试继续补发当前状态及未确认回执。折叠后当前决策字段不变，模型能直接看到的旧状态变少。历史反事实回放无法确定模型实际会采取的行动、服务端缓存命中率或成功率。

### 复核

在完整工作区中运行 `npm test`，依赖兄弟目录中的 DSH、历史夹具和回归用例。运行源码位于 `src/`。离线复核脚本、分组结果和源码校验清单位于工作区 `experiment_records/delta-v4d-lite-20261227/`。回退可使用父标签独立检出，勿将不同版本的断点目录混用。

## 父版 Delta v4D · 4.1.0-rc.1

独立候选版，父版本为历史实跑的 `delta-v4-d5ce0fbb`。新实验使用新会话和新的审计目录。原版文件、旧成绩、计费方式、Critic、Monitor 和任务上限保持不变。下文“父版本”记录原 v4 的来源。

使用协议 3、`routeDiversity: true`、独立的 `branchSeed`（本次为分支作业 ID 的 SHA-256）。未开启时沿用 v4。断点宿主在还原并核验历史工作区后，提供 `verifiedStart`，其中包含与 Solver 相同的公开 transcript、其 SHA-256 observationHash 和宿主模型 route。Planner 读取最近 6 条截短回执。历史回执不计入新证据或成功检查。无断点时保留原来的只读侦察。

初始规划和停滞复核鼓励提出 2 至 3 条有依据的不同路线，允许只有 1 条可行。仅首次在已保留的路线里抽样，候补评分至少 0.60，与最高分差至多 0.10。合并同首步或同目标且同机制的抽样机会，权重为 1/(1+10×分差)。文本匹配只能过滤明显重复。记录 `semantic_initial_selection` 中的候选、归一化概率、抽样值和选中路线，重新加载不再抽样。后续换路仍按当前评估选择，保留停滞排除和切换理由要求。

同级原项目及 DSH 离线依赖齐全时运行 `npm test`。回退请执行 `git worktree add --detach ../Delta_v4_restored delta-v4-d5ce0fbb`，使用新的会话目录。版本包和清单保存在 `../experiment_records/delta-v4d-20261227`。

## 父版本 Delta v4

这是在冻结版 Delta 上独立修改的五基准复测版。保留上下文感知的语义探索、独立 Critic、原有 Monitor 和求解预算。与早期 Delta2 自进化实验中的 v4 分开管理。

冻结版源码指纹为 `5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6`。本次部署源码指纹为 `d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea`，共 45 个模块。详见[文件指纹](../experiment_records/dv4-five25-20261219/source.json)。

## 行为变更

[目标与复核](src/working-goals.mjs)借鉴 Recuris 的目标验收方式。语义规划器在已有请求里提出最多六个工作目标。每项目标保留验收条件，可选填目标文件和检查命令。通过状态需要本次任务中实际执行的检查回执，目标变化后重新验证。模型声明、未执行的命令和无法运行的测试都不能充当通过依据。独立 Critic 在检查计划与判定阶段均收到目标和现有回执。复核指出的具体缺口会回到求解器，修复提示随工作区变更或三步操作失效。

明确引用的公开说明限读一层、64 KiB。交付检查把确定的文件和有明确问题依据的条件文件合并到原有清单，遇到工时要求时给出实际会话时长。不会自动替求解器写答案或填数字。既有测试只保留断言及 mock 相关行的摘要和行号，检查更改时发一次独立复核提醒。最多跟踪八个文件，每个文件 256 行检查，覆盖工具可识别的路径。复杂 shell 脚本中未暴露的路径、跨多行的断言仍可能遗漏。

[近期回执](src/receipt-history.mjs)在未修改的工作区内保留至多三份近期读取结果，总上限两万字符，遇到写入、命令执行或活动后台任务时失效。更久的信息仍按 ID 分页索取。[路线执行](src/semantic-planner.mjs)把换路建议落到下一项任务。发现重复页或连续读取时，提示根据当前缺口做针对性实现或验证。没有禁读或提前停止。

## 验证与实验

在本仓库的 Delta_v4 目录执行 `npm test`。使用 Node 24.4 以上及仓库内已有的 DSH 离线加载器。Windows 需允许 Git Bash 正常启动。[最终测试记录](../experiment_records/dv4-five25-20261219/run-3.log)含 1 项原版边界对照和 98 项候选版测试。

本次在 example-host 的 `/EXAMPLE_WORKSPACE/dv4-five25-20261219` 上复测，运行目录为 `five`。基准、题目、镜像及解题预算继承 `dr-five25-20261219`。单独启动新版，原版与 Recuris 复用历史成绩。光追仅修正评分容器的 chroot 权限，原有两份源码分别通过 5 项官方测试。[Delta 补评](../experiment_records/dv4-five25-20261219/delta-path-verified.json)与[Recuris 补评](../experiment_records/dv4-five25-20261219/recuris-path-verified.json)单独保留。AP26 的公开说明冲突仍存在，比较时标记。

在服务器批次目录使用 `five/venv/bin/python -B report.py` 导出状态。将结果保存为本地 JSON，执行 [compare.py](../experiment_records/dv4-five25-20261219/compare.py) 并传入该文件路径，即可按完整题目 ID、实际结算用量和共同通过题计算。默认读取启动快照。该组使用了审计时看过的题目，只用于验证回归。

服务商返回临时不可用且没有官方分的尝试由 [recover.py](../experiment_records/dv4-five25-20261219/recover.py) 单独登记。原始队列派完、总在跑数低于 8 时启动，每题最多一次，所有单题计数归零。正式统计只取新尝试。原轨迹、已结算用量和待核对请求分别留存在旧目录与 report 的 interruptions 字段。首例为 pylint-7080，第 20 次请求收到 HTTP 200 后返回 server_error，未给出用量。原 19 次已知用量为 649,324 Token。
