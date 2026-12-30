# EAGer-adapt 断点续跑 · 2026-12-27

example-host 上的实验根为 `/EXAMPLE_WORKSPACE/motivation-classics-20261220`。新增批次 `eager-swe0-20261227`、`eager-swe1-20261227`、`eager-tba-20261227` 各设 4、4、8 个执行位与请求位。对应上一张汇报表的 10 道 SWE-Verified、5 道 TB2.1 和 5 道 AppWorld。SWE-Gym 训练集未纳入。断点对照读取旧批次的高温组首轮可见输入，摘要在每次真实首轮注入前核对。只运行新增方法，旧组保留。

## 与论文的对应关系

参照 [Scalena 等，ICML 2026](https://proceedings.mlr.press/v306/scalena26a.html) 的无标签分配方式及[作者实现](https://github.com/DanielSc4/EAGer)。官方 API 的纯工具调用在实测中没有返回参数概率，因此将生成树应用到断点后的首份行动计划。各叶计划只在第一轮交给 DSH，之后沿用原生工具。高温组原始角色标识 high 只控制 DSH 通道，实验标签为 eager-adapt。该适配引入了额外的规划步骤，不能把差异完全归因于分叉。不同叶子可能对应相同语义路线，不能由叶子数量推断语义覆盖率。

生成阶段基于冻结首轮消息，规划上限每条路径 512 Token，按返回的前 20 个候选的对数概率归一化计算自然对数熵。超过 2.4 和已有熵值的第 99 百分位时，共享分叉前缀，强制第一和第二候选 Token 分别从官方 Beta 前缀接口继续，丢弃后缀但保留完整计费。默认启动预算每个 SWE 断点 10 条，TB 和 AppWorld 各 5 条。若存在节余，按基准将最多 2M 条预算分给已达 M 的断点，全程不读解题分数。本批 20 棵树都用满初始额度。报告时应将每棵树视作聚类单位，分支非独立重复样本。

## 复核

控制脚本位于 `eager-controller-20261227`，功能预检单列于 `eager-capability-20261227`。官方 DeepSeek，原广东固定 IP，禁回退。请求与已观察到的返回同为 deepseek-flash，指纹 73542ed2c8053d571c85d712aa4ac397，具体权重快照未披露。DSH 0.2.0-rc.2，规划和 Solver 温度 1.3，辅助 0.3，关闭思考。执行阶段每条沿用 200 轮、400 请求、600 工具、7200 秒、单请求输出上限 16384。首轮规划的请求数、Token 和费用单列，汇总资源时须加上生成树成本，按物理请求去重。

逐批读取 state-eager.json 与 events-eager.jsonl。planning 下的每棵树保留 tree.json、每个节点的原始概率和 physical.jsonl，每条求解在 runs 下保留 injected.json、physical.jsonl 和官方评分 official.json。pytest-7324 的 r1000 在前缀续写时返回 0 个输出 Token，HTTP 200 且回报完整输入用量。原记录保留，费用校正见 settlement.json。resume_tree.py 复用 17 个有效节点，只请求未完成的两片叶子。实际计费须依据校正值替换原预留。
