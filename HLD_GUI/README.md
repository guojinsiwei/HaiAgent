# HLD_GUI

HLD_GUI 是独立的条件协作范式自进化库，当前版本 0.4.1。Python 包名为 `hld_gui`，核心只依赖标准库，不导入或复制 SAGE 的执行器。

它接入已有 Agent 的五个角色，按当前语义状态选择协作范式，并记录角色间的信息交接。训练阶段可以产生、修改、合并或删除范式，同时学习适用条件和优先级。候选通过开发集和确认集的父子配对评估后，调用方才可显式发布。两者均属于候选选择过程；最终收益由冻结候选后的独立测试入口评价。新任务固定使用一个已发布版本，在途任务不会跟随版本变化。

## 与宿主的分工

| HLD_GUI 负责 | 宿主 Agent 负责 |
|---|---|
| 范式表示、条件选择、五角色调度 | 语义探索、经验管理和五角色的推理实现 |
| 信息输入选择、观测版本与新鲜度约束 | 真实截图、语义信号、GUI 动作及执行回执 |
| 候选生成接口、配对评估规则、版本发布 | 新环境创建、官方评分、环境清理和实际计费 |

核心库将语义探索和动作解析留给宿主，不执行模型生成的 Python，不让候选修改角色提示词、工具权限、原题或终止协议。仓库提供的实验宿主在这一接口外实现任务内经验闭环。当前可学习范围为协作条件、优先级、角色顺序、条件步骤和信息流；候选为严格 JSON 数据。

完整接入需要宿主提供五角色调用入口。只有一个不可拆分 `agent.run()` 接口的闭源 Agent，无法直接获得角色级调度能力。`FunctionHost` 支持通过外部回调适配，无需继承库的基类或修改宿主源码；具体能否完整接入取决于宿主暴露的接口。

## 安装与验证

```powershell
python -m pip install -e .
python -m unittest discover -s tests -v
python examples/offline_cycle.py
```

源码直接运行可使用 `$env:PYTHONPATH=(Resolve-Path src).Path`。离线示例使用模拟宿主和固定提案器，演示训练反馈、真实调度、两阶段评估、发布及版本隔离。它不调用模型、不操作真实 GUI，也不证明任务效果。

## 最小接入

```python
from hld_gui import Episode, FunctionHost, Registry

# 两个回调由接入方实现，分别返回 Observation 和 RoleReply。
host = FunctionHost(observation=observe_current_state, invocation=invoke_existing_role)
episode = Episode(host, Registry("artifacts/registry").pin(), sink=write_trace_event)
episode.dispatch("start")
# 宿主按自己的任务生命周期继续调用 step 或 review。
episode.dispatch("step")
```

`Observation(task_id, task, revision, signals, data)` 中的原题与 task_id 在一个 Episode 内固定。`data` 是 JSON，截图、记忆和其他大对象通过宿主拥有的引用传递；宿主负责将引用解析为真实内容。评分器、标准答案、密钥不属于角色观察。

`revision` 是观测序号，成功执行 Solver 后必须产生更大的序号；即便画面未变，也应记录新的观察事件。同一序号不能对应不同观察数据。宿主提供当前语义信号；缺失信号表示未知，不能当作 false。

`invoke(RoleRequest) -> RoleReply` 只执行被请求的角色。请求含原题、观察、显式选中的 artifacts、固定版本 ID、范式、步骤和 deadline。每项 artifact 携带生产角色与观察序号。模型输出或 GUI 执行不确定时不应隐藏重试。宿主遵守 deadline，并返回这一角色调用实际产生的输入/输出 Token；未知用量使用 None。`Episode.calls` 统计角色调用次数，不能直接冒充底层 API 次数。

角色输出的 channel 固定：Converter→contract、Planner→plan、Solver→action、Monitor→assessment、Critic→verdict。只有 Monitor 可更新协作信号；完成声明由宿主提供，内部接受判定只由 Critic 返回。`RoleReply.revision` 指向本次请求的输入观察，Solver 返回后库重新读取宿主的新观察。原始角色输出内容由宿主按其既有协议验证。

宿主语义信号可用值为 `route_blocked`、`no_progress`、`evidence_conflict`、`experience_conflict`、`evidence_missing`、`plan_stale`、`replan_requested`、`completion_claimed`。Monitor 更新对当前片段后续步骤立即生效；下一次 `observe()` 返回的信号描述最新观察。库不额外调用分类模型来猜测这些状态。

## 协作范式

```python
from hld_gui import Bundle, Paradigm, Step

candidate = Bundle((Paradigm(
    name="conflict_review",
    phase="step",
    when={"evidence_conflict": True},
    priority=10,
    steps=(
        Step("monitor", inputs=("plan", "action")),
        Step("planner", inputs=("contract", "assessment"), fresh=("assessment",)),
        Step("solver", inputs=("plan", "assessment"), fresh=("plan", "assessment")),
    ),
),))
```

一个 Bundle 最多 32 个范式，每个范式最多 12 个步骤。`when` 是已知布尔信号的合取；选择顺序为优先级、条件数、名称。步骤可以有自己的 `when`，因此 Monitor 新产生的信号可以控制后续角色是否运行。无隐式追加 Planner 的路径。

`inputs` 是允许交接的 channel，缺失的可选输入会省略。`fresh` 声明必需且必须来自当前观察的输入。未标为 fresh 的历史计划仍携带旧 revision，宿主必须保留这些元数据，不能把它们当作新的观察证据。缺少首个实际步骤所需输入时，可在任何调用发生前选用其他范式或基础流程；中途依赖失败会停止，绝不执行基础流程重放已有动作。

三个阶段的基础流程固定：start 为 Converter→Planner→Solver；step 为 Monitor→必要时 Planner→Solver；review 为独立 Critic。start 仅可执行一次。step 遇到宿主完成声明时转 review。被拒绝的 review 需要新观察才可再次执行。Critic 的内部接受结论和 benchmark 官方成绩分开处理。

## 学习与发布

```python
from hld_gui import Feedback, Gate, Registry, learn

registry = Registry("artifacts/registry")
parent = registry.pin()
result = learn(
    parent,
    training_feedback,       # list[Feedback]，只允许 train
    development_ids,
    confirmation_ids,
    proposer,               # state -> Proposal
    evaluator,              # (task_id, bundle, split) -> Evaluation
    heldout_ids=test_ids,
    task_groups=task_family_ids,
    gate=Gate(),
    out="artifacts/learning-round-001",
)
if result.approved:
    registry.publish(result, expected_parent=parent.identity)
```

首次使用 `Registry.initialize(Bundle())` 创建只有基础流程的版本。`Feedback` 包含 task_id、轨迹和 attribution，可选择 selection、coordination、execution 或 unknown。归因由调用方提供；库不会把解题失败自动归为协作问题。

`learn()` 每次只处理一个候选。提案器只收到父版本与训练反馈。运行时轨迹包含选择、角色输入来源、输出、观测版本和用量；调用方可以结合宿主原始轨迹构造训练片段。长轨迹的筛选与完整来源留存由实验层负责，库不会偷偷裁剪训练材料。

开发集和确认集逐题交错评估父候选与子候选，两个阶段都通过才返回 approved。默认每阶段至少 4 题，总分和满分数不得下降、不得出现逐题退步；质量持平需至少节省 5% Token，质量提高时最多允许 25% Token 增长。这些是可配置的首版筛选规则，不能解释成统计置信保证。

训练、开发、确认和测试 ID 必须不重叠；提供 task_groups 时还会检查模板家族隔离。正式研究使用 `learn(..., study=Study(study_root))`：在首次回调前核验协议，持久化单次学习准入，定稿候选后阻止继续搜索，开发验证通过才准入确认集。更换输出目录不会重置同一研究。未传 Study 的调用保留为局部学习与接入原语，不能据此声称已执行研究级隔离。

`Evaluation` 的 score 来自官方宿主评分，usage 仅填项目用量。环境、传输、未知动作效果或清理异常返回非 complete 状态和 error；未知用量阻止发布，已知费用保留，库不自动重试。OSWorld 宿主对已知的角色协议耗尽保留 method_failure，并按当前桌面官方评分；该处理需预先冻结、对所有方法一致应用。维护层由外部实验层单独记账，实际总开销也应保留。学习回执分别记录提案用量和全部候选评估用量；失败候选不从学习成本中删除。

`Registry.publish()` 重新验证两阶段回执，再核对当前 active 是否仍为 expected_parent。版本、回执与发布历史按内容保存；active 原子切换。在途 Episode 使用启动时固定的 Bundle，新发布只影响后续任务。注册表是受信任的本地存储，哈希用于完整性与身份校验，不验证外部评价器是否诚实。发布锁异常残留时停止发布，需检查原持有者，库不会擅自删除锁。

## 可选模型提案

```python
from openai import OpenAI
from hld_gui.proposals import OpenAIProposer

# SDK 由调用方安装和管理；密钥、base_url、模型均由调用方配置。
sdk = OpenAI(max_retries=0)
proposer = OpenAIProposer(sdk, model=model_name)
```

适配器使用现成 SDK，单次提案单次请求，固定协作契约与 JSON 结构。截断、重复字段、未知用量和传输异常不会自动重放，失败响应的已知用量会进入学习回执。候选结构只有 `Bundle.from_dict()` 一处最终校验。SDK 的创建、关闭及服务商配置由调用方负责。

## 代码结构

| 模块 | 单一职责 |
|---|---|
| schema.py | 范式、条件与步骤的版本化格式和校验 |
| contracts.py | 宿主、观察、交接和用量数据类型 |
| runtime.py | 一次任务的范式选择与有界执行 |
| learning.py | 提案、数据隔离和两阶段配对评价 |
| registry.py | 不可覆盖版本及显式原子发布 |
| proposals.py | 可选 OpenAI 兼容提案传输 |
| gepa.py | 可选 GEPA 搜索适配；复用候选格式和学习入口 |
| study.py | 持久化研究协议、接触历史、候选冻结和最终测试准入 |

核心库不包含 benchmark 调度器、GUI 环境或模型计费；这些由 `experiments/` 接入层负责。当前仓库也不提供自动后台维护服务或在线无验证更新。真实任务收益需由冻结配置的对照实验评价。

## 可选 GEPA 训练后端

安装 `pip install '.[gepa]'`。适配器固定使用实际验证过的 `gepa==0.1.4`，通过其公开 `optimize` / `GEPAAdapter` 接口搜索完整 Bundle JSON。运行库无需安装 GEPA，适配器也不创建模型客户端。

```python
from hld_gui.gepa import GEPAProposer

search = GEPAProposer(
    model_proposer,         # state -> Proposal，与 OpenAIProposer 接口相同
    search_evaluator,       # (task_id, bundle, split) -> (Evaluation, trace_dict)
    training_ids=search_train_ids,
    selection_ids=search_selection_ids,
    max_evaluations=96, max_proposals=8, minibatch_size=2, seed=2302,
    out="artifacts/search-001",
)
result = learn(parent, training_feedback, development_ids, confirmation_ids,
               search, release_evaluator, heldout_ids=test_ids, task_groups=groups)
if result.approved:
    registry.publish(result, expected_parent=parent.identity)
```

`training_ids` 和 `selection_ids` 都属于 `learn()` 的 training 池，且互不重叠。GEPA 仅从 search_train 的任务轨迹产生反思，内部选择集用于候选选择；外层 development、confirmation 和最终 test 均不传给优化器。每轮搜索固定这套划分，单个优化器实例只运行一次，已有产物目录不静默恢复。

搜索以官方得分为主，对满分任务增加最多 0.001 的 Token 排序奖励；正式发布仍使用预先冻结的 Gate。搜索最多消耗声明的实际评价次数和提议次数，首版关闭通用文本 merge。非法候选在 GUI 前拒绝；环境、清理或未知费用异常中止该轮并保留回执，不把它们当零分搜索反馈。已知角色协议耗尽沿宿主的预先声明规则评分并标记。适配器显式阻断 GEPA 内部异常重试引发的重复模型请求。

`Proposal.usage` 只计反思提议。新增 `SearchReceipt` 保存所有真实搜索试跑，包括未被采用的候选；`LearningResult` 分别报告 `proposal_tokens`、`search_known_tokens`、`search_unknown_runs` 和发布验证的用量。发布入口重新核验候选身份与搜索回执。原有单候选提案接口继续可用。

`python examples/gepa_cycle.py --output runs/gepa-cycle-new` 使用真实 GEPA 引擎、固定编辑器和模拟五角色宿主，验证完整搜索、确认、发布、新任务加载、旧任务固定版本和朴素对照隔离；模拟成绩只证明接口链路。

## OSWorld 实验接入

`experiments/` 与库源码分开：`gui_host.py` 实现固定五角色模型回调及请求账本；`role_protocol.py` 集中角色输出格式、动作参数和引用校验；`task_memory.py` 管理一次任务内的经验；`osworld_environment.py` 接入现成、带源码哈希的 OSWorld 环境；`train_osworld.py` 组织子进程评价；`prepare_study.py` 离线分离学习载荷与测试载荷；`evaluation_report.py` 只计算配对统计。它们不导入 SAGE，各角色协议、模型、截图、动作空间和资源上限在两组间一致。

朴素对照固定 `Bundle()`，使用基础五角色流程；训练组从相同 Bundle 出发，仅学习协作条件、顺序和信息交接。实验宿主为本项目新编写的最小接入实现，其成绩用于 HLD_GUI 两组对比，不能直接解释成与历史 SAGE 相同宿主的增益。

0.3.0 的准备包沿用 72 道学习题，分为 64 道搜索题和 8 道选择题，另有 18 道开发、18 道确认。旧版 66 道测试池和选出的 30 道保持归档，按历史回归数据解释。新的最终测试预留来自本地元数据审计：369 题中保守排除 350 个历史开发/回归分配或诊断 ID、另排除 2 个已确认 Google Drive ID，剩余 17 题。其状态为 `unverified`：远端与人工接触史仍不完整，部分存在历史基线记录，当前不能认证独立泛化。组标签仅排除规范化题面完全相同的任务，语义近似家族仍需审计；17 题覆盖不代表完整 benchmark。

旧准备计划为8次提议、每次2题、96次搜索评价，最多覆盖24道学习题。用户随后要求扩大覆盖，新研究 `hld-gui-covered72-20261128` 改为每批4道搜索题、16次提议、280次搜索评价上限，使用GEPA公开批采样接口按固定种子无遗漏遍历64道搜索题，加8道选择题。`require_full_coverage=True` 检查每道学习题有效评价和64道搜索题进入反思，覆盖不足阻止正常完成。工程异常仍保留为不完整状态；完整覆盖以实际回执为准。

每次 GUI 评价使用独立进程和新环境，原生评分仅交给实验评价器；模型看不到评分实现或标准答案。模型客户端禁用重试，未知请求不重放；环境清理失败会保留资源占位和 hold 回执。`USER-STOP` 文件阻止新派发。当前适配不自动恢复失败搜索、不改变旧实验，也不包含后台维护服务。

准备包在 `runs/evaluation-design-20261128/prepared/`：`study/` 只存协议与接触元数据；`learning/campaign.json` 只含学习、开发、确认题的完整载荷；`evaluator-only/tasks.json` 单独封存测试题。学习入口无法从自己的任务表派发测试题，也不会自动转入测试。测试文件不传给反思器，不记录于学习配置。正式部署应由独立评估账号或挂载持有 evaluator-only 目录；同一文件系统所有者仍有读取能力，当前库提供流程隔离，未实现操作系统级沙箱。

仅在用户恢复实验后，学习命令为 `python experiments/train_osworld.py --config prepared/learning/campaign.json --output /absolute/new/train`。冻结结果后，独立测试命令另加 `--trained-run /absolute/new/train --test-tasks /evaluator-only/tasks.json --output /absolute/new/test`。两个入口均检查停止标记；本轮准备包带 `USER-STOP`，不会自动运行。旧 0.2.0 配置被新入口拒绝，旧归档与停止中的部署不修改。

`Study` 锁定题单、任务载荷哈希、代码、模型/资源配置、搜索上限、Gate、主指标及异常分析规则。未知历史的测试在读取载荷前被拒绝；后续可用 `resolve_test_provenance(status, evidence, exposed_ids=..., exposed_groups=...)` 追加一次审计结论，保持原题单、候选与协议哈希不变。仅允许在准备或训练完成阶段登记，已知接触禁止标为 `audited_unseen`。此接口记录人工审计证据，不自行证明历史真实性；将其标为 `regression` 只产生回归结论。

最终测试通过 `check_test()` 只读预检、载荷校验和 `begin_test()` 原子消费，绑定固定初始流程及学习结束版本。正常候选被拒绝时最终版本保留初始流程，避免只报告成功进化的研究；学习工程异常会阻止最终比较。全部测试题、执行顺序和两组配置预先固定，测试过程中不重新挑版本或发布。工程异常保留原费用、未知项和未完成分母，当前规则不自动补跑。

0.3.1将角色协议稳定性分成两层。宿主先无模型规范化：合并可无损合并的重复文本列表、剔除其他角色字段、把三击别名映射为官方`CLICK + num_clicks=3`，行为字段冲突仍拒绝。无法本地确定时，实验外`ProtocolGuard`最多调用一次API，只重写既有回复的格式，不重新解题或产生新动作。维护调用、Token、缓存和未知请求写入`maintenance-model.jsonl`及每题`maintenance`回执，不进入方法Token/API统计。若一次维护仍失败，该题保留`method_failure`并按当前桌面进行官方评分，整批继续；报告必须披露维护介入率与维护成本。

0.4.0 在实验宿主补全任务内经验闭环：真实动作前后观察形成 `T#` 转移，Monitor 根据展示的截图登记条件、结果、经验和下一步探查；Planner 逐条判断召回经验是否适用，并把采用或重新核查的经验绑定到 `R#` 路线。Solver 执行动作后，下一次 Monitor 回评更新这些经验的使用次数与结果，遇到未知效果可明确记录 `unknown`。经验只在本题内保留，容量默认 32 条、每次召回最多 4 条；截图仅记录哈希和引用，不跨题加载经验，不读取评分或答案。`experience.jsonl` 留存绑定和回评事件，关联成功次数不能直接证明经验的因果收益。

经验的登记、检索和回写使用标准库，无新增固定模型请求，复用原有 Planner、Solver 和 Monitor 调用。核心范式格式与学习范围保持不变，范式仍决定何时调用角色及交接哪些信息。新研究显式冻结 `task_memory_enabled=true`、`memory_capacity=32`、`memory_recall=4`、`role_protocol_retries=1`、`role_output_mode="json_object"`。关闭 `task_memory_enabled` 可做固定协作图的经验消融；两组需要各自预先冻结配置，不能在已开始的 Study 中切换开关。

角色协议采用同一处校验，默认请求 JSON 对象。`json_schema` 模式仅在服务商实际支持相应结构化输出时启用，普通 JSON 对象模式仍依赖宿主校验。已知回复的语义字段或引用错误允许原角色在 GUI 执行前同帧重检最多一次，其 API 与 Token 计入方法；外部维护层继续只修格式、单独记账。未知请求、未知用量或动作效果不确定时停止该尝试，不自动重放动作。当前新增闭环与协议约束只完成离线验证，成功率、Token、费用和进化收益均需真实对照实验确认。

0.4.0 改动了宿主方法与源码哈希，必须准备新的 Study；现有 0.3.1 生产研究及其初始对照、轨迹、费用和停止状态保留，不能替换代码后直接接续或重新签写旧协议。`prepare_study.py` 仅为新目录填充上述明确默认值，保留显式消融配置，同时继承已知接触历史；更换版本或研究目录不会消除任务曝光。旧预留测试仍遵守原准入状态，不能因新建研究自动认定为未见数据。

`report.json` 分别输出计划题数、完整配对数、无效/缺失数、成功率界限、配对子集变化，以及任务家族 bootstrap 区间。配对不完整时不生成总体推断；区间不能证明数据独立，也不估计多次模型运行的随机性。实际工程费用保留在全部观察费用中，方法效率只统计完整有效配对；搜索、提案和发布验证另列。服务地址和密钥文件路径由部署配置注入，密钥内容不写入库或产物。

## 如何解释进化收益

固定协作图的历史回归使用 `experiments/frozen_eval.py`，复用同一 `Evaluator`、GUI worker 和费用账本。`seal_plan()` 固定题单、源版本、Bundle、模型配置与并发上限，运行期间不训练、不选择或发布新图。此入口显式标记为 `frozen_regression`，不消费 Study 的独立测试，也不把历史题重新声明为未见数据。计划中的 protected_ids 禁止纳入预留测试。

运行命令为 `python experiments/frozen_eval.py --plan /absolute/plan.json --output /absolute/new/run --workers 8`。如需首题检查，可加 `--max-new-cases 1` 正常暂停，随后用相同计划和目录加 `--resume` 接续未尝试题。已完成题、零分和工程失败均不自动重跑；未知效果或清理未确认保留占位与隔离记录。方法和维护费用分别汇总，源配置漂移或 USER-STOP 阻止启动。

项目长期评估规则见 [AGENTS.md](AGENTS.md)。0.3.0 已将同一 Study 的一次学习、冻结后测试、协议哈希、持久化接触登记落实到代码。`expose(ids, reason)` 登记人工或外部开发接触，触及保留测试家族后阻止继续使用该研究。跨项目资料需要导入 history；库无法发现未登记的人类浏览，也无法阻止操作者新建账本并遗漏旧历史。禁止以重建 Study 清空选择历史，当前没有实现可反复自适应复用测试集的统计算法。

搜索中的胜出分数、靶向题的修复和发布门禁通过各自支持局部结论。泛化结论还需要预先冻结的选择流程、可审计的开发隔离、独立评估和配对不确定性分析。开发集可被反复使用，但不能在报告中充当最终独立证据。软件相关策略本身可以合理；应检查它是否泛化到未见过的同类任务，避免通过题号、特定答案或评估细节记住题目。

参考：[自适应数据分析与保留集复用](https://arxiv.org/abs/1506.02629)、[Meta-Harness 的数据隔离与评估说明](https://github.com/stanford-iris-lab/meta-harness/blob/main/ONBOARDING.md)。文档补充不修改已归档实验，也不恢复用户已停止的任务。
