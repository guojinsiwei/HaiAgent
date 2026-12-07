# 停止、17条新增轨迹审计与0.4修复

用户要求停止实验并修复。本轮主15题和重测2题全部停止；STOP-VERIFIED.json确认准确归属worker/Harbor/协调器0存活、运行容器0，USER-STOP保持。4条被用户中止的尝试不按原worker生成的exit130工程文本计为方法失败，未知费用和原轨迹保留，未自动补测。

new-trajectories.json逐条覆盖17条新增模型轨迹，包含结果、模型与命令计数、重复命令、工具构成、角色判断和日志SHA。审计没有抽取私有答案供Agent使用。

| 直接证据 | 判断与修复 |
|---|---|
| largest-eigenval 351命令/21不同；regex-chess 598/22；重测largest-eigenval 189/8 | 重复状态在Monitor清空actions后丢失。新增跨复核的probe计数，在原生steer消息中明确要求落实实现或区分性验证；保留原工具执行机会，不以停滞杀题。真实收敛效果尚待实测。 |
| count-dataset-tokens 351/173；extract-moves-from-video 404/60；protein-assembly 250/36；重测code-from-image 461/176；pytorch-model-recovery 141/15 | 空转不限于两道题。辅助建议只改变面板不代表执行；现通过原生steering进入Solver待处理消息，记录下一动作、实现观察及未验证状态。 |
| code-from-image Critic连续指出缺转录/实现/output文件；辅助额度耗尽后仍以普通exit0提交 | 验收缺项跨新证据、解析错误和额度耗尽持久保留。Critic可继续使用宿主预算，辅助建议配额不再阻止验收。缺项只由后续有效正面执行证据验收解除；普通成功读取不能变成未审查提交。 |
| protein-assembly被context_limit结束 | 删除512KiB序列化字节硬停，由原生模型窗口与上下文压缩管理。继续保留显式费用/工具/任务时限及未知费用不重放。 |
| 当前只有shell/evidence；HLD拥有read/write/edit工具 | 接入同版本DSH官方fs-local、fs-observation-policy、tool-fs、attachment-local。代码文件使用上游完整有界窗口，不再二次滤掉缩进/代码行；图像引用不破坏。 |
| HLD四次read_image均失败（两次侦察门控、两次模型未声明图像输入） | 更正前次分析：不能把成功视觉输入算作HLD优势。图像能力必须由路由明确声明，保持deepseek-flash的文本声明，不擅自更换模型。 |
| qemu-alpine-ssh官方失败为FileNotFoundError:sshpass | 单列评分环境依赖。已取得系统仓库sshpass1.06-1并在原任务镜像、无网络、零模型下验证可执行。verifier_prerequisite.py在未来新入口的lifecycle_guard前接入，按SHA核验并设置评分PATH；官方断言不改，preflight_guard在缺依赖时拒绝付费准入。仅版本验证，不宣称完整SSH评分已通过。 |
| raman-fitting Critic用高R2替代参数正确性；torch-pipeline-parallelism用源码特征替代实际分布式运行，官方报目标API异常 | 验收策略增加输出定义、真实端到端执行、目标库版本和进程数要求。未向Agent写入官方参考数值。这是验收机制修复，数值求解/分布式算法正确性仍需真实重测证明。 |

本地70/70与Linux70/70离线验证通过，包含真实Bash、文件创建/读取/字面编辑、图像归档及路由传递、Steer实际到达下一Solver请求、负面验收跨降级保留、超过400调用仍准入等。依赖准入另外2项零模型检查通过。

评分依赖包SHA256 b31772d638e8debf2c7422bb6e2531da14964e378e31d9c46cba372bc4bd2e0a；可执行文件SHA256 1d804c5dfa6da0db4a4465232ad9117003df2ea8f0fc68d9e48700d4373a4568。二进制与发行许可保存在surf3独立prerequisites目录，未修改系统安装。

修复暂存路径：/mnt/data3/surf3/t-hld-repair04-20261130，USER-STOP存在，没有协调器或模型任务启动。旧15题/2题运行包及评分保持原样。未来接续必须新建尝试并采用entry-repaired.py、worker-repaired.py及两个外部依赖钩子，不允许直接恢复旧队列。
