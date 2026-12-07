# 0.5追加15题，合并30题

用户要求多部署题，新增paired50冻结题序中排除原15题后的前15题：log-summary-date-ranges、sam-cell-seg、extract-elf、pytorch-model-cli、mteb-leaderboard、schemelike-metacircular-eval、rstan-to-pystan、video-processing、dna-assembly、git-leak-recovery、path-tracing、model-extraction-relu-logits、hf-model-inference、chess-best-move、make-mips-interpreter。没有按新方法结果挑题，官方文件哈希及历史HLD回执已锁定。

surf3目录/mnt/data3/surf3/t-hld-v05-extra15-20261201。协调器已启动，PID2333303/start_ticks307005764仅作定位。独立队列在原15题pending耗尽后补空位，两个队列合计上限5；原队列有pending时不给补充队列抢位，避免两个协调器竞争同一容量。启动时补充15题仍等待，不能称已15实际解题。

运行包、Python环境、外部评分依赖及全部模型参数与当前0.5一致。无模型调用次数/累计Token上限，600工具/7200秒/单请求180秒/每题8CNY历史费率估算保持；新增15题预算上限120CNY估算，合计30题240CNY估算，并非供应商账单。无自动付费重跑。原始停止批次不恢复，原在途0.5任务不重启。

ENTRY-VERIFY确认生产入口及依赖加载，ready.json/launch.json/historical-hld.json为部署及配对回执，实时查看progress.json/state。
