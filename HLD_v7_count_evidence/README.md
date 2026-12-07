# HLD V7 产物证据修复版

当前候选 `144a7ec8b8ae` 从 `7dbec88c91fe` 派生。上一版在八道 TB2 上通过五道，光追全图余弦为 0.977231。本版在同一对输入、同一标签的评分表达式变化时提示核对口径，也能在输入指纹和脚本内容相同、仅临时文件改名时识别重复诊断。历史光追最后 132 条提议中，离线重放有 120 条收到换路反馈，首次发生在 E179。正式成绩以各题官方评分为准。[上轮八题成绩](verification/eight-7dbec88c91fe-final.json) · [真实回执回放测试](verification/renamed-diagnostics.test.mjs) · [当前源码锁](verification/source-lock.json)

更早的版本沿革及两道退化题的分岔见[前轮八题审计](verification/round-regression-audit.md)。下文保留早期候选的计数证据设计。

本版沿用 HLD V7 的 DSH 入口与上一版实验配置，从冻结版本 `64cd2605e83b` 派生。它处理一种在真实轨迹中发生过的误判：自建检查只确认了表有六行，求解器却把它当成了“已从输入数据恢复六条正确的边”。

宿主在子目标和产物指纹匹配时读取公开 CSV，分别记录行数与不同记录数。复合判据继续保留未核实的部分。只有公开题面明确要求该文件满足相同数量时，可复现的数量矛盾才会在提交前返回给求解器。修正文件后按新指纹重新判断。

对小型端点表，宿主还能引用相同输入版本上的历史观测，列出当前表与独立计算共有、各自独有的无向连接。有明确公开方向约定时，它按具名列读取父子关系。无向连接吻合、满足字母顺序和从数据识别因果方向是三个不同的判断。

运行需要 Node.js 24 或更新版本。部署入口、模型和预算参数见 [DSH 配置](config/headless.patch.yml)。在本地工作区运行下列命令可复查测试与冻结片段。

```sh
npm test
npm run test:workspace
npm run test:core
node verification/decision-snippets/replay.mjs
```

默认片段重放只生成或核对已冻结的模型输入。原生宿主测试使用真实 DSH 和安装了 pandas 的 Python，可运行 `node verification/decision-snippets/native-host.mjs --python <解释器绝对路径>`。跨版本回归与历史片段对照使用同一工作区的母版和既有验证夹具。

[本轮验收与中间失败](verification/decision-snippets/results.md) · [源码锁](verification/source-lock.json)
