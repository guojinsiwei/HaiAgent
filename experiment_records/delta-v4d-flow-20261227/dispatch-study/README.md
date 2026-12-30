# 原生同轮读取

建议在 `Delta_v4D_Lite/src/plugin.mjs` 第 290 行生成 Solver 的固定政策时追加一次 `independentReadHint(config.routeDiversity)`，在新候选中单独加开关。无需增设工具或改变规划、交付和验收。模型自行选出输入已知且彼此独立的少量只读请求，分别给出工具名称和参数，等待每项回执。状态变更、Shell、依赖上一条观察的请求维持逐步决策。

## 本地证据

DSH 0.2.0-rc.2 的 `dsh-agent-loop/lib/index.js` 第 506–525、1152–1154 行从一次回答取出多条调用，照常逐项准入。注册了 `isConcurrencySafe` 的 read 可并行。grep、glob 默认独占执行也可共用一次 Solver 决策。每个工具仍独立计数。TB/AppWorld 的 `release/official_client.py` 第 99–110 行逐条校验唯一 ID 和参数，`release/worker.mjs` 第 100–104 行交给 DSH。部署时保留旧的工具清单校验，缺工具时不引导使用。首条 Solver 正文有变更，需重做候选的零调用离线封签。

运行 `node --no-warnings --loader ./HLD_cli/scripts/offline-dependency-loader.mjs --test experiment_records/delta-v4d-flow-20261227/dispatch-study/dispatch.test.mjs`。真实 DSH 与 Lite 执行钩子、固定模型输出和内存只读工具，规划、监控与 Critic 关闭。三项读取逐轮执行共四次 Solver 请求，同轮声明共两次，均含最后答复。独占与并行模式都保留三条原始证据。中间工具被拒时只执行两项，下一轮仍有三份工具结果，其中一份说明拒绝。测试只验证执行机制。

## 实测判据

按同一断点和编号配对，比较成功率、Solver 请求数、总输入、非缓存输入。按物理请求的 toolnames 记录同轮采纳率，对照逐项拒绝、重复读取、读完后立即要求换路的比例。额外的无关工具和失去中间决策机会可能抵消收益，不用“多工具比例越高越好”作评价。
