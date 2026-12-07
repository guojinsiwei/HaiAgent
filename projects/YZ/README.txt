2026-11-02 交付接口修复（0.6.0+delivery1）

配置 benchmark_native_delivery=true，并明确 benchmark。AndroidWorld/VisualWebArena 采用明确的 FINAL_ANSWER 文本；JSON 是后备输入。纯 GUI 完成无需 JSON 封装，仍须经过原有 Critic。WebArena-Verified 保留结构化交付。未启用开关的旧调用保留原有行为。线上 0.6.1 衍生候选为独立的 0.6.2-delivery；历史成绩和旧发布快照未重写。

YZ 0.6.0（2026-10-30 合并版）

本目录是新版 YZ 的统一源码入口，合并已验证的协议提示、单位保留、关键条件 Critic 和 Critic 引用修复提示。此前各候选目录与实验记录保留供比较。内部 python.suz_agent、SUZController 等模块名保持兼容。

此次合并保留五角色框架、原生截图观测、真实证据引用、路线和记忆逻辑；没有加入未找到状态自动验收等尚未验证的语义改动。

工程接入

integrations/webarena_verified 包含与已验证发布一致的 Web worker、表单状态采集和登录辅助模块。scripts/stage_web_worker.py 将三者作为一个单元打包，避免只复制 worker 而漏掉依赖。
integrations/osworld/qemu_frame.py 保存已验证的异步截图读取修复，需由已有 OSWorld environment 截图钩子调用；它不会自动改写外部运行器。

Web 宿主 launch.py 仍须继承已验证的 /admin 基础地址、只供评测使用的表单 ID 配置、请求/控制器门控挂载和原费用账本。模型不得接收网页源码或预期字段值。已有 runtime/harness、CPU VM 镜像及网站部署继续复用，本文不提供新账号、密钥或环境重建。

脚本 stage_critic_release.py 根据传入的现有 model-config.json 创建新目录；模型、API、预算、历史费用和任务限制由该配置继承。禁止覆盖正在运行的目录。Web worker 与宿主集成、OSWorld 截图钩子在部署前均需重新做真实环境预检。config/example.json 是禁止真实调用、预算为零的示例，不是本次实验的运行配置。

版本与验证

release-manifest.json 记录文件哈希、来源和本次验证范围。CHANGELOG.txt 汇总已合并内容与未处理问题。validation/ 只存本合并版的新验证回执；此前候选的测试与真实模型 A/B 结果从 provenance/merge-sources.json 指向原证据。

运行条件沿用已有环境：Node >=22、Python 及项目原有依赖；图像、OCR、Playwright 和 Linux 计费锁按所用运行器配置提供。上游冻结代码与许可文件保持原样。

本次完成源码合并和本地验证，未替换线上版本、重启任务或发起付费调用。
