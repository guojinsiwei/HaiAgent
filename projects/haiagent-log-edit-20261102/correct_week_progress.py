from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.text.paragraph import Paragraph

base = Path(__file__).resolve().parent
doc = Document(base / 'HaiAgent团队研发日志_分周版.docx')
texts = [
    '本周围绕 GUI 智能体开展方法迭代和对照实验，项目从 SUZ、KaM 逐步整理为 YZ。完善了视觉交互的语义转换、路线落实检查、子目标依赖、任务内记忆和结构化上下文，使规划与进展判断能够关联实际动作和截图。完成阶段增加主动核验，并修复完成格式、答案单位保留和证据引用提示等问题，合并形成 YZ 0.6.0。',
    '实验方面，在 OSWorld 和 WebArena-Verified 上运行同批各 50 题的对照，涉及自身方法、裸 OpenCUA、VLAA-GUI、ASM 和 Agent S 适配版。针对运行中出现的流式传输中断、大截图请求失败、网页登录及表单证据漏采等问题开展排查、修复和补跑，并核对官方评分，将预算停止、工程异常与正常解题失败分别记录。',
    '结合真实轨迹复审了 110 条尝试，重点检查协议反复修复、上下文开销，以及对象身份、筛选范围和商品全集覆盖等验收问题。使用冻结截图和上下文完成两轮 Critic 定向测试，共调用真实模型 38 次。其中，引用修复提示的对照中，新提示 4 次均通过实际校验，旧提示通过 1 次；该结果仅支持局部修复有效。',
    '为扩展后续对照，接入 Agent S3，并完成 Agent Alpha 论文方法复现及真实虚拟机快照恢复验证。已启动 S3、VLAA、ASM 的 OSWorld 小批量预赛，Alpha 的整链路验证和其他平台接入仍待完成。同时梳理 YZ 的五角色机制与论文贡献，结合老师反馈讨论操作前后核验、证据范围和错误放行问题，可信核验算法仍处于方案研究阶段。',
]
p = doc.paragraphs[9]
formatting = deepcopy(p.runs[0]._element.rPr)
props = deepcopy(p._p.pPr)
p.runs[0].text = texts[0]
for r in p.runs[1:]:
    r.text = ''
old = doc.paragraphs[10]
old._p.getparent().remove(old._p)
for value in texts[1:]:
    el = OxmlElement('w:p')
    el.append(deepcopy(props))
    p._p.addnext(el)
    p = Paragraph(el,p._parent)
    r = p.add_run(value)
    r._element.insert(0,deepcopy(formatting))

roles = [
    '负责 YZ 核心机制迭代、实验分析、日志复审及论文贡献与核验方向梳理。',
    '负责评测环境、批量任务运行、工程问题排查及评分与开销汇总。',
    '负责对比方法复现与适配，整理 DSH、Recuris 和 TACO 对比材料。',
]
for row,value in zip(doc.tables[1].rows[1:],roles):
    p = row.cells[1].paragraphs[0]
    p.runs[0].text = value
    for r in p.runs[1:]:
        r.text = ''
out = base / 'HaiAgent团队研发日志_分周核订版.docx'
doc.save(out)

(base / 'week-audit.txt').write_text('''核对范围：2026-10-26 至 2026-11-01，排除 11 月 2 日新增修复和新实验。
以用户最新保存的分周版为底稿，保留第一周与用户调整的标题。
第二周原稿仅写两步预检，遗漏真实迭代、批量实验、评分排查、日志复审和论文讨论。

证据文件：
projects/SUZ-planner-critic-v04/UPGRADE_REPORT.txt（10月27日主动核验与规划改进）
projects/KaM-structured-context-20261029/CONTEXT_MIGRATION.txt
projects/KaM-structured-context-20261029/HLD_CONTROL_MIGRATION.txt
projects/kam-matched100-20261029/DEPLOYMENT.txt（50+50题启动记录）
projects/gui-transport-repair-r20-20261028/MAINTENANCE.txt
projects/opencua-matched100-20261030/score-audit/AUDIT_REPORT.txt
projects/yz-log-review-20261030/REVIEW.txt（110条尝试，含补跑；非同版本pass@1）
projects/yz-log-review-20261030/TARGETED_TEST_20261030.txt（30次真实调用）
projects/yz-log-review-20261030/REPAIR_HINTS_TEST_20261030.txt（8次真实调用，新4/4旧1/4）
projects/YZ/CHANGELOG.txt（0.6.0合并记录）
projects/gui-seed-selection-20261030/INTEGRATION.txt

已阅读聊天：
回顾近期对话并改进 YZ：01a18b57-8556-70d0-8775-4c5c961dcaf9
回顾项目对话信息：01a1785a-aead-70b0-8870-f10622d20c13（10月30日S3/VLAA/ASM试运行，Alpha快照真实验证；整链路尚未完成）
包装语义探索学术框架：01a18c03-c719-7d43-ae45-b19b4efbe560（10月31日机制与角色梳理）
设计GUI操作核验算法：01a195d5-fb2d-7a63-aae3-8d9d09050305（11月1日可信核验讨论，属于研究方案）
梳理 YZ 方法贡献点：01a19238-ba2e-7271-adee-9748820ebb10
梳理 YZ 的三点贡献：01a19626-8e22-7463-bb95-226316def44c
提交仓库中的代码：01a17715-ed7e-7442-9992-21135920f0fb

人员分工沿用原文职责，不将项目记录中缺少独立归属证据的各项修复分配为某成员的个人完成成果。
''',encoding='utf-8')
print(out)
