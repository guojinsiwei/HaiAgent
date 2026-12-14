# Delta 实测冻结基线

**冻结标签 `DELTA-20261208-5e342ae55aae`**。冻结日期为 2026 年 12 月 8 日，方法是 HLD V7 Evidence Delta recovery。后续实验和代码改动从该版本复制到独立目录，冻结目录作为对照存档。

| 项目 | 冻结值 |
|---|---|
| Delta 源码树 SHA-256 | `5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6` |
| 母版源码树 | `6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0` |
| Recuris 对照 | `64b623381cde988b4b1a21cca2ebdb3537564595a00fb72dbfa18cf0131253f9` |
| 正式 Delta 运行包 SHA-256 | `509a9403250caef81e71543a4da9f22d21d40ddb1babcb82adf8359a683bcc5c` |
| Delta 重试运行包 SHA-256 | `e1b00f8937540224634de54d648aeff93e7e38bb5a70b6a807a2577a4384abec` |
| API 与模型 | RelayCore `deepseek-flash` 和 `gpt-6.1-sol`，GPT 使用账户尾号 `ab40` |
| 近期实测单次配置 | 7200 秒解题，400 次模型请求，600 次工具调用，50 元本地估算上限 |

`source/` 有 44 个从实测包按源码锁逐文件提取并校验的 Delta 源文件。`runtime/` 保存正式和重试两个原始运行包。`profiles/` 保存 surf3 的 SWE 和 TB2 代表性实验配置、启动和评分适配器及 API 覆盖文件。`wz7/profiles/` 保存 WZ7 的 SWE 配置。各服务器的文件哈希、实验目录和代表性的正式运行加载回执均载于清单。 [surf3 冻结清单](FREEZE.json) · [WZ7 冻结清单](wz7/FREEZE.json)

服务器各有一份独立快照，分别位于 `surf3:/mnt/data3/surf3/hld-delta-freeze-20261208-5e342ae55aae/snapshot` 和 `WZ7:/data/share/lizh639/hld-delta-freeze-20261208-5e342ae55aae/snapshot`。本地的 WZ7 配置与 surf3 共用校验值相同的源码和运行包。

## 冻结时的 SWE 实验快照

2026 年 12 月 8 日 20:02（北京时间）。原 25 道加扩样 10 道，仅统计两边均有有效官方分的同题。

| API | 已配对 | Delta 通过 | Recuris 通过 |
|---|---:|---:|---:|
| DeepSeek | 32/35 | 18/32 | 15/32 |
| GPT | 35/35 | 24/35 | 21/35 |

DeepSeek 当时仍有 4 条方法成绩在补跑。后续分数可继续记入实验台账，冻结标签始终指向上表对应时点已核验的源码和运行配置。
