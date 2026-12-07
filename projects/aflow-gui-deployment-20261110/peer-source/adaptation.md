# 适配记录

## 版本和范围

仅实现 AFlow GUI 适配。`upstream-lock.json` 记录实际 checkout commit、Python 版本以及全部 105 个作者文件的 SHA256。作者源码未改动，导入时禁止写入 bytecode，并在使用工具前核对完整哈希。作者原始依赖文件保留；适配环境另以 `requirements.lock` 锁定带哈希的依赖。上游保留 MIT 授权。

## 逐项修改

| 文件 | 适配及原因 |
|---|---|
| `adapters/aflow_gui/upstream.py` | 直接加载锁定的 DataUtils、ExperienceUtils、ConvergenceUtils、GraphUtils；不重写选父公式。 |
| `adapters/aflow_gui/search.py` | 按作者顺序实现 W0 评估、选父、读源码/提示/经验/开发日志、生成 modification/graph/prompt、重复评估及经验更新。将原无限生成/去重循环改为显式尝试上限，并计入共同预算。 |
| `common/model_client.py` | 用同一计费入口覆盖优化器及所有解题角色。传真实 PNG 内容，记录 request ID、usage、缓存 Token、费用和状态。真实服务配置无默认 GPT/Claude/embedding；密钥来自环境变量。 |
| `common/gui_broker.py` | 共用 observe/llm/act/finish；动作校验、截图频率、逐题上限及真实反馈。候选仅能向模型传本 episode 已发出的截图。无 DOM、文件、终端或评分能力。 |
| `common/isolation.py`、`common/worker.py`、`common/sandbox_security.py` | AST 仅做前置筛查；真正边界是独立进程、Landlock 文件读取/写入限制、seccomp 系统调用白名单、清空环境及资源上限。在限制前将 graph/prompt 读入内存，此后不授予任何项目或用户文件读取权；仅允许公共系统运行库。禁止创建网络 socket、启动子进程、访问其他进程/凭据内核接口。工作流加载在隔离进程内完成，避免宿主直接导入候选。 |
| `common/evaluator.py` | 每任务每重复新环境/进程/状态，结束后再调用可信评分。区分程序错误、预算停止、未知请求、环境故障及用户停止。环境失败不冒充任务零分。 |
| `common/budget.py`、`common/records.py` | 并发原子预留；调用、Token、episode、时间共同限制。发送前写入持久账本；未知费用不释放预留、不自动重试。 |
| `common/freeze.py` | D_select 独立选版；冻结候选源码、提示、依赖及安装版本、运行时代码、模型、动作协议、题单与配置。重载先核验哈希，不调用优化器，也不写全局经验。 |
| `common/practice_gui.py`、`fixtures.py` | 真实浏览器练习界面与明确标注的模拟模型，用于检查持续截图/动作闭环；不计为正式 Benchmark 成绩。 |

## 论文、源码和联调配置差异

- 直接沿用锁定 DataUtils：分数先乘 100；alpha=0.2、lambda=0.3。论文 Appendix A.6 伪代码是 alpha=0.2、lambda=0.4；正文公式后的说明又写 alpha=0.4、lambda=0.2。未静默合并三种口径，以锁定作者代码为准。来源：[论文](https://arxiv.org/html/2410.10762)、锁定 `scripts/optimizer_utils/data_utils.py`。
- 作者 `Optimizer` 默认 max_rounds=20、validation_rounds=5；锁定 `run.py` 会以命令行默认 validation_rounds=1 覆盖构造默认，sample 默认为 4。离线联调显式配置为两个新候选、两次重复、sample=3，初始化额外列账。不是论文默认或正式比较预算。
- 直接沿用 `get_top_rounds` 的源码行为：按轮聚合、排序截取后，若第一轮在截取结果中再把它放前面。它并不会无条件把 W0 追加到候选池；与论文“持续保留初始工作流”的文字差异保留在核对表。
- 成功经验的定义是子分数严格高于父分数；相等归 failure。作者格式化经验把成功修改也写为不可重复提出，这是修改去重语义，不等于该任务零分。
- 作者 `Optimizer.test()` 固定 rounds=[1]；本实现独立选版后显式加载冻结胜者。保留作者收敛工具，是否启用由配置明确决定。
- 作者数学/代码题的答案格式、执行器和操作节点由 GUI broker/operator 适配替代；保留 Custom 与 Python 条件、循环、局部状态和多角色组合自由度。没有增加 ZH 的路线/经验发布逻辑。

## 尚未验收

服务器兼容性：首次使用 bubblewrap 时，学校服务器先拒绝虚拟网卡配置，进一步测试又拒绝用户 UID 映射。未修改主机安全设置。改为显式配置的 Landlock+seccomp 后端；服务器内核报告 Landlock ABI 7。本机和服务器均按实际后端做权限测试，不能读取评分文件、获取继承凭据、连接外网或访问其他进程。Landlock 不隐藏路径存在性等元数据，因此检查真实读取权限，不将“stat 不存在”当成隔离证明。另保留 bubblewrap 后端作为可选机制，绝不在限制失败时无声降级。

真实模型端点调用、官方 OSWorld/AndroidWorld 环境、正式数据边界与近重复审查、模型精确快照和费用预算尚待冻结。隔离使用宿主内核，不能替代针对恶意内核漏洞的虚拟机安全审计；正式运行还应按学校服务器策略审核资源限制。当前费用报告中的零费用来自 mock，不代表真实模型免费。
