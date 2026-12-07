# 15题历史HLD配对实验

2026-11-30 部署至 surf3 / l20-G8600-V7：`/mnt/data3/surf3/t-hld-matched15-20261130`。已启动独立队列，5并发；首批5题处于零模型环境预检，后续10题等待。协调器 PID1516593，start_ticks305621208；PID仅作定位。

对比对象为此前持续使用的 `tb2-hld-recuris50-20261020` 中 HLD arm，非 Recuris、THLD 或 regression6b。15题旧官方评分、Token及未知请求标记保存在远端 historical-hld.json，完整50题只读摘录保存在本目录 hld-original50.json。六条配对旧记录有 unknownUsageRequests，不能把记录消耗宣称完整结算。

匹配配置：Taotoken anthropic-messages API、deepseek-flash、temperature0、thinking off、128000上下文、16384输出、400请求、600工具、7200秒、180秒单请求、每题8CNY历史峰值估算；累计Token无硬上限。15题总上限120CNY估算，不自动重试。正式默认5M预算仍保留，此次通过显式 hld-matched 配置启用历史限额。方法自身的进展门控、辅助角色按需输出、滤网、压缩调度和停止机制属于T-HLD处理。

任务固定为 code-from-image、tune-mjcf、portfolio-optimization、count-dataset-tokens、largest-eigenval、headless-terminal、build-cython-ext、password-recovery、extract-moves-from-video、protein-assembly、qemu-alpine-ssh、torch-pipeline-parallelism、pytorch-model-recovery、regex-chess、raman-fitting。选择规则为原五道退化题加冻结50题清单顺序的前十道其他题；本轮没有按新版成绩筛题。

任务instruction、测试、镜像文件系统和配置沿旧预检核验；每题先Offline原生预检再实际解题与官方评分。旧队列停止标记保留。尚无本轮成功率或Token效率结论。
