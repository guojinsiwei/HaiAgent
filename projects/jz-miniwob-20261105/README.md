# MiniWoB++ 接入与四路首测

用户授权本轮总预算20元。八个独立任务进程按四路并行调度，各自使用浏览器、控制器、目录与模型账本；SQLite共享账本在请求前预留费用，覆盖解题与批次学习。每题最多3元，学习最多2元，总上限始终20元。未知请求保留预留，不自动重跑。

任务：form-sequence-3、search-engine、email-inbox-forward、navigate-tree，各使用20261105、20261106两个种子。前三类分别提供多阶段表单、查询后检索、邮件阅读与转发，树状导航补充层级路径探索。任务资源固定为MiniWoB提交7fd85d71a4b60325c6585396ec4f48377d049838；BrowserGym 0.14.3、Playwright 1.44.0安装在独立目录。

JZ仍只接收任务目标和截图。模型输出经过原生动作解析后，将坐标与键盘操作翻译为浏览器调用；不向模型提供DOM、AXTree、元素ID或评分。坐标按BrowserGym截图缩放因子转换。官方BrowserGym MiniWoB任务评分用于结果，内部JZ验收与官方分数分开记录。定时参数沿用BrowserGym默认值。

`smoke.py` 无模型调用，检查四个独立进程确实同时运行、任务重置、截图、动作和评分接口。`start.py` 只在烟测通过且没有已有启动记录时启动后台。`run_batch.py` 执行八题，全部正常完成后进行一次批量学习（最多两次模型请求），生成候选但不自动发布。20元上限同时约束四路解题和学习。

这轮是接入与经验积累测试，尚未跑完整四组消融。任务耗尽资源或无候选也要保留结果，不能将接通环境等同于自进化收益。新增USER-STOP.json可阻止排队任务及批次学习启动，正在执行的任务仍受已配置上限约束。

本地适配器：projects/JZ/yz_source/python/miniwob_adapter.py。学校实验目录：/data/share/lizh639/jz-live-validation-20261104/miniwob-20261105。源码锁、启动PID、结果分别保存于source-lock.json、launch.json、status.json。旧实验和其账本不改。
