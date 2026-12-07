# JZ 真实轨迹工作流复盘（2026-11-06）

本轮按用户要求修复图表达和学习入口，并立即复盘四个消融组的既有 MiniWoB++ 训练轨迹。各组当前模型均为 `glm-5.3-flash`，使用 low 思考强度。复盘独立于正在运行的解题进程，原成绩、活动注册表和全部账本预留保留。

修复新增 `monitor_latest_ineffective` 和 `monitor_stalled` 图条件，依赖当前路线、当前观测、已接受的 Monitor 反馈及尚未解决的恢复项。初始图不变。学习函数要求明确的 `workflow_decision`，支持绑定父图哈希的 `workflow_patch`，归一化后仍由原生完整图、证据来源及发布门控检查。观察到无效动作或停滞时，主动检索同组已评分训练历史。

远端独立目录为 `/data/share/lizh639/jz-live-validation-20261104/graph-review-20261106`。部署源码锁为 `8d84df96bb35e89539d06a23ace0374f89317f967b85992aa143a70366d5dd9d`，基于正在运行的三组源码 `187eb3dca2f3e7407282b7eec36df7e2b0a10221650b37ab45d256b369eadad7` 复制后覆盖六个审查文件。线上解题源码未被原地替换。

每组独立复制注册表，保留完整原始来源与分析记录，仅迁移副本源码锁。直接输入选取八条同父版本训练轨迹，覆盖表单、检索、导航、问题样本与成功反例；其余已评分训练轨迹进入可检索历史。选择偏向诊断已知问题，本轮不能作为无偏的成功率对照。去协作组继续禁止协作经验及工作流更新。

`replay.py` 支持 `--prepare-only`，随后相同参数启动真实复盘。每组最多两次实际调用、两元，四组上限八元，全部计入原 MiniWoB++ SQLite 的累计 1000 元硬上限。`request-started.json` 阻止中断后自动重复发送。零 GUI、不自动发布、不将训练轨迹用作独立收益验证。

结果以 `run-1/<arm>/summary.json`、`learning/workflow-decision-*.json`、`learning/history-search.json` 及原始请求/回复为准。候选入库、Graph 改变和验证发布分别统计。最终结论见 `RESULT.txt`。
