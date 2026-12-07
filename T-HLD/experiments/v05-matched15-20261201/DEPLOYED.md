# T-HLD0.5新15题实验

用户2026-12-01明确授权部署开跑。新目录surf3 /mnt/data3/surf3/t-hld-v05-matched15-20261201，独立fresh attempts，旧轮次停止和原成绩保留。已启动协调器PID2309125，start_ticks306985348（仅定位），15题、5并发。

同此前15道TB2任务，比较对象仍为历史paired50的HLD arm。deepseek-flash、Taotoken anthropic-messages、temperature0、thinking off、128000上下文、16384输出、600工具、7200秒、180秒单请求、8CNY/题历史费率估算、120CNY整轮；无累计Token或模型调用次数上限。调用次数与环境交互轮次分开，不把辅助角色/压缩调用当作环境轮次。无自动重试。

明确差异：历史HLD有400调用上限，本轮按用户要求取消；公共Python采用历史HLD同哈希档案；QEMU评分外部补齐同SHA sshpass依赖，官方评分断言不改。角色控制、滤网、文件工具、纠偏与验收采用0.5方法。

修复包Linux75/75离线检查已通过。ENTRY-VERIFY.json确认生产Harbor入口、评分依赖钩子与部署哈希在零模型/零VM下核验。每题仍沿原生预检、解题、评分/清理流程；首批启动时处于环境预检，无实际成功率结论。后续状态查progress.json、state及官方verifier回执。
