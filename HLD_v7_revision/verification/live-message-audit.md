# 首轮诊断的 Solver 重复调用

读取 `tb2-hld-v7-revision-diagnostic4-20261202` 和 `tb2-hld-v7-repair2-paired5-20261202` 两批真实作业的 `agent/live/dsh-home/sessions/--app--/<sessionId>/session.v4.jsonl.zstd`。下表计数是读取时的快照。分母为已有 `step/start` 的 Solver 步数，中列为含 `kz-state-update` 的步数，右列为该通知 JSON 只有 `observations` 的步数。

| 作业 | Solver 步数 | 有状态通知 | 通知只有 observations |
|---|---:|---:|---:|
| 新版 WAL `PgdEUNn` | 213 | 209 | 181 |
| 新版 distribution `PUcENx4` | 144 | 143 | 121 |
| 新版 Raman `TE2Tabd` | 197 | 197 | 165 |
| 同期冻结 V7 Raman `oixGvrT` | 72 | 61 | 0 |
| 历史冻结 V7 distribution `ZEmtseU` | 60 | 54 | 0 |
| 历史冻结 V7 WAL `mVA7koS` | 83 | 57 | 0 |

新版 WAL 第 7 步前，原生 `tool/result` seq 58 含 348 字符回执。seq 61 追加用户角色通知，包含之前的命令片段、退出码和证据 ID，省略 stdout。seq 63 的新 `assistant/message` 再次请求同一命令。下一步 65、68、70 重复同样的顺序。第 9 步还收到提醒 seq 77、换路 seq 78 和恢复建议 seq 79，seq 81 仍重发，seq 83 被控制器拦下。第 10 步没有状态通知，模型又提出相同动作，工具实际执行。因此，仅去除回显的改动还需要配对验证，拦下一次也不足以消除循环。

新版 distribution 第 42 步前 seq 307 已有 116 字符结果，seq 310 只回显观察，seq 312 再次调用。新版 Raman 对应序列为 305（847 字符）、308、310。冻结 Raman 第 8 步则在 seq 68 的工具异常后收到运行上下文 seq 71、完整状态 seq 72，模型 seq 74 改为写脚本。冻结 V7 也会把控制消息放在工具结果之后。

DSH 在 `dsh-agent-loop/lib/index.js:1061` 追加通知后组装请求，`dsh-llm-pi-ai/lib/index.js:1299` 保留原生工具结果。部署版 `solver-context.mjs:38` 把新证据写入通知，普通轮只带命令片段。建议让普通观察只通过原生回执抵达 Solver，将通知留给实际控制变化与压缩后恢复。原生日志显示独立模型响应和不同 call ID。现有记录可复核客户端消息序列，无法判定模型对某条消息赋予何种权重或供应商内部缓存行为。本次审计仅使用已有记录。
