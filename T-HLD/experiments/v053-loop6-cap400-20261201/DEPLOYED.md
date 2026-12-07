# 六题循环修复实测，400 调用上限

2026-12-01 用户要求部署几道题并恢复 400 调用上限。surf3 独立目录 /mnt/data3/surf3/t-hld-v053-loop6-cap400-20261201，T-HLD 0.5.3，六个全新 attempt，5 并发，无自动重试；旧队列和旧成绩原样保留。本轮选 portfolio-optimization、tune-mjcf、largest-eigenval、model-extraction-relu-logits、dna-assembly、regex-chess，均来自刚完成重放的循环卡点，其中历史 HLD 成功 4 题、失败 2 题。本小批不能代表全量 TB2 成功率。

每题 maxRequests=400，由同一个账本覆盖 Solver、Planner、Monitor、Critic、格式纠正和模型压缩。本地提取式恢复零模型，不占调用数。第 401 次在新预留与供应商派发之前拦截，记 request_budget_exhausted；调用数与环境交互轮次分开。

其余参数继续沿用此前 HLD 对照：Taotoken anthropic-messages、deepseek-flash、temperature0、thinking off、128000 上下文、16384 输出、600 工具、7200 秒整题、180 秒单请求、8 CNY/题历史费率估算，六题合计最多 48 CNY 估算额度；无累计 Token 上限。公共 Python 同历史 HLD SHA，原任务/镜像 pins、Harbor 官方评分和清理保持。400 调用上限为用户本次明确恢复，之前无上限的实验记录不改写。

修复包 Windows/Linux 各 83 项零模型回归通过；正式 Harbor 入口、评分依赖、源码哈希零模型/零 VM 检查通过。launch.json 记录监督进程身份，实际解题以每题 requests.jsonl 的真实结算响应及 effective-config.json 为准；LAST-STATUS.json 保存最近只读快照，不能将 preflight/solving 占位直接当作已有模型响应。
