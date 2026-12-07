SUZ 0.4：Planner 与 Critic 独立升级副本，2026-10-27

本目录来源于 ../SUZ-semantic-five-role。运行中的 v0.3 和历史实验均保留，
本次未部署到服务器、未启动模型调用、未使用显卡。完整说明见 UPGRADE_REPORT.txt。

Planner 增加一次计费的协议修复。两次失败保留当前路线及待处理问题，
取消按旧分数自动换路。执行后的路线复查必须检查完整任务 G0 和未解决的
目标矛盾，引用实际执行证据；错误目标上的局部变化无法登记为路线进展。
停滞或目标矛盾要求提交诊断及重新评估的替代路线。

Critic 增加实际 GUI 核验阶段：提出覆盖全部公开目标的 1–3 项检查，Solver
通过原 OpenCUA 执行链操作界面，程序记录新截图及动作证据。Critic 对单项
检查作出继续、完成或不匹配判断。多步检查保持同一编号；仅执行一个动作
不会自动完成检查。全部检查完成后，独立原图审计及逐项目标审查共同决定
能否提交。未解决的问题交回 Planner。WAIT、旧证据、伪造检查编号均无法
绕过该阶段；预算不足或协议持续失败会停止该题并保留原因。

Python 实验入口与 config/example.json 默认启用 active_verification 和
route_feedback；直接使用底层 Node 控制器需显式传入 activeVerification=true、
routeFeedback=true。新模式快照版本为 3，拒绝 v0.3 的版本 2 状态。
旧兼容测试显式关闭新协议，新增集成测试使用真实 Node 桥和冻结的动作解析器。

部署须采用算法增量包，禁止把本目录完整覆盖运行目录。本地副本保留了 Windows
离线测试使用的 shared_budget.py，服务器已有 POSIX FIFO 计费修复必须保留。
运行 scripts/package-upgrade.py 生成带新旧 SHA256 的增量包；其中不含
shared_budget.py、生产配置、密钥、历史结果。未来部署前逐文件核对基线哈希，
遇到差异停止覆盖并合并服务器修复。现有预算与配置不会自动扩大或替换。

以下为继承自 v0.3 的背景说明；旧测试数量与旧快照说明仅对应旧版本。
--------------------------------------------------------------------------
SUZ 0.3：GUI 语义轨迹五角色版本
基于 SUZ-repair5，2026-10-26。

运行角色为 Converter、Planner、Solver、Monitor、Critic。Advisor 的诊断职责合并进
Planner，模型通信中不再单独调用 Advisor。本目录为独立实现版本。

Converter 接收当前截图，以及尚未转换的真实操作和对应前后截图，每批最多 4 条。
它输出当前界面状态、操作含义、可见变化、保持不变的属性、未知项，并将本批连续
交互整理为语义片段。原始 E/F 编号必须逐条对齐，每个 E 恰好属于一个片段。
截图和执行事件保留在原档案中；语义记录作为 Converter 的解释存储，不能直接
改变任务进展、完成状态或 TaskMemory。

转换结果通过共享 semantic_trace 提供给 Planner、Monitor 和 Solver。当前状态的
frame_id、fresh/stale/unavailable 状态、pending_count 和 history_complete 均显式
传递。失败后保留旧记录及未处理队列，当步回退到原始图像，后续监测时重试。
每帧至多一次转换器角色调用，协议不合法时允许一次修复；两次请求均进入计费。
Solver 每步继续读取真实当前截图。Critic 独立审计直接读取原始任务和原始图像，
不接收转换器语义结论。界面文字在所有角色中均作为不可信任务数据处理。

保留窗口内的旧语义片段可以按当前界面关键词召回，使用确定性词匹配，每次最多
2 段，每段附一条代表性交互的原始前后截图。匹配结果仍需检查条件适用性。
超过保留窗口的历史继续由 TaskMemory 和原始事件档案承担，不提供无限历史检索。

沿用原有调度：首次规划；当前路线默认每 8 次动作派发复查；Monitor 有至少
2 条当前路线执行证据支持停滞/回退时触发；连续 3 次同样操作且每次前后截图
完全相同时触发。Monitor 默认每 2 个观察步检查，页面往返和低视觉变化可提前
触发检查。Planner 两次调用至少相隔 2 个观察步。

初始规划和周期复查无需诊断字段；异常触发时，Planner 在同一次响应中返回
诊断字段 diagnosis.alternatives（1–2 个有证据的原因假设、辨别性检查、变化前提）
和路线计划。异常触发沿用强制选择其他语义路线的规则，周期复查允许保留有效
路线。诊断裁剪和可选视觉警告随异常 Planner 请求处理。合并响应通过验证后才
提交路线和记忆复核，协议失败不会留下半份计划。

Converter 在首次规划、计划中的监测或重规划之前调用，结果在同一帧内复用。
待转换记录达到 4 条时也会启动一次转换，避免稀疏监测配置造成积压持续增长。
普通 Solver 步骤无需同时运行五个角色。它复用 role_model；所有模型请求仍经过
同一 MeteredClient、预算、请求次数和时间限制。预算或传输 RunStop 保持全局停止。
五角色数量不代表调用费用降低。

本地扩展验证结果见 LOCAL_TEST_REPORT.txt：122 项自动化测试、10 个闭环情景及
232 步压力场景。新增闭环情景复现入口：
  <python-with-requirements> -m python.local_scenarios --output runs/<fresh-scenario-name>
模型与桌面均为测试替身，控制器、执行解析、记忆、计费和验收使用实际实现。

关键实现位置：
  src/semantic-trace.mjs：语义记录、片段、来源校验、有界上下文和任务隔离。
  src/controller.mjs：转换批次、共享上下文、合并诊断、原有调度和验收边界。
  src/prompts.mjs：五角色提示词及 Converter 输出结构。
  python/suz_agent.py：真实调用顺序、计费、协议修复与裁剪分发。
  python/offline_demo.py：脚本化五角色接线演示。

Converter 输出示例结构（具体文字均需由所供应截图支持）：
{
  "current_state": {
    "frame_id": "F2", "app": "Editor", "surface": "Save dialog",
    "visible_facts": ["Filename field is empty"], "unknowns": ["Persistence unverified"]
  },
  "transitions": [{
    "evidence_id": "E2", "before_frame_id": "F1", "after_frame_id": "F2",
    "operation": "Click Save", "observed_changes": [],
    "unchanged": ["Save dialog remains visible"], "unknowns": ["File write unverified"]
  }],
  "segments": [{"summary": "Interaction with the Save dialog", "evidence_ids": ["E2"]}]
}

开发与离线验证（在本目录执行，Python 3.11+，Node 22+）：
  node scripts/preflight.mjs
  node --test tests/*.test.mjs
  <python-with-requirements> -m unittest discover -s tests -p "test_*.py" -v
  <python-with-requirements> -m python.offline_demo --output runs/offline-demo
Windows 本工作区可复用 ../SUZ/.venv/Scripts/python.exe。受限沙箱中将 TEMP/TMP 指向
本目录下的 runs/test-tmp 后再运行测试，避免系统临时目录权限问题。

frozen-hld-v8 与 vendor/opencua 继续按锁文件校验，未修改。控制器快照版本升为 2，
拒绝直接加载旧版控制器快照；运行入口仍要求全新的任务目录。
config/example.json 默认 allow_live=false、budget_cny=0。此版本仅经离线机制测试，
没有新增真实 GUI 成功率或成本收益结论。真实评测需使用另行配置的外部多模态 API
及 CPU 桌面环境，继续遵守 AGENTS.md 的部署约束。
