from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.text.paragraph import Paragraph
from docx.table import Table

base = Path(__file__).resolve().parent
source = Path(r'C:/Users/54177/Desktop/中级实训日志.docx')
doc = Document(source)
templates = {k:deepcopy(doc.paragraphs[i]._p) for k,i in [('date',7),('heading',8),('body',9)]}
table_template = deepcopy(doc.tables[-1]._tbl)

def append_p(kind,text):
    el = deepcopy(templates[kind])
    p = Paragraph(el,doc._body)
    p.runs[0].text = text
    for r in p.runs[1:]:
        r.text = ''
    doc._element.body.insert(len(doc._element.body)-1,el)
    return p

doc.add_page_break()
append_p('date','2026 年 11 月 2 日至 11 月 8 日')
append_p('heading','进度')
progress = [
    '本周在 YZ 基础上推进经验学习和工作流自进化。周初验证了单智能体的经验适用性判断，修复条件判断与汇总结论不一致的问题，随后逐步形成 CM、JZ 版本。将跨任务经验分为解题经验和协作经验，两类经验分别学习、生成候选和验证；协作经验用于调整角色节点、执行顺序和条件分支，发布后的工作流由后续任务继承。',
    '实验方面，完成 MiniWoB 多步任务接入和消融试运行，并为 OSWorld、WebArena-Lite 建立统一的截图到单动作执行基座。按基线、语义探索、任务内经验、探索与任务内经验组合、加入跨任务经验、完整工作流进化设置六组加法消融。统一题单并隔离训练、开发、验证和保留集，至周末将正式题量确定为 OSWorld 每组 150 题、Web 每组 149 题，持续运行和核对逐题评分。',
    '针对候选工作流验证成本高、发布门槛过严的问题，新增 ZH 作为第七组，调整学习频率、提案修复和发布流程。使用真实训练轨迹截取局部决策片段，在相同截图和上下文下比较父版本与候选，得到下一动作即停止。已完成真实模型片段验证并发布试用候选；片段检查反映协议可执行性，解题效果继续通过后续任务与保留集评估。',
    '运行维护中重点排查桌面启动、浏览器导航、模型传输、评分接口和并发排队问题，补充私有环境隔离、冷启动限流与故障记录，保留原始成绩、费用和版本信息。Map、Wikipedia 因数据和环境准备尚未满足要求，相关任务继续等待。同步梳理论文中的经验学习、工作流进化贡献及批量实验方案，明确工程故障、学习开销和任务成功率的统计口径。',
]
for value in progress:
    append_p('body',value)
append_p('heading','人员分工')
el = deepcopy(table_template)
doc._element.body.insert(len(doc._element.body)-1,el)
table = Table(el,doc._body)
roles = [
    '负责经验学习与工作流进化机制、JZ 和 ZH 版本迭代、实验设计及结果分析。',
    '负责评测环境、批量实验运行、并发与故障排查，汇总评分和调用开销。',
    '负责 baseline、benchmark 调研与对比材料整理，协助核对实验配置。',
]
for row,value in zip(table.rows[1:],roles):
    p = row.cells[1].paragraphs[0]
    p.runs[0].text = value
    for r in p.runs[1:]:
        r.text = ''

out = base/'中级实训日志_更新至11月8日.docx'
doc.save(out)
# Confirm the user's saved historical content is preserved exactly.
original = Document(source)
assert [p.text for p in doc.paragraphs[:len(original.paragraphs)]] == [p.text for p in original.paragraphs]
for i,t in enumerate(original.tables):
    assert [[c.text for c in r.cells] for r in doc.tables[i].rows] == [[c.text for c in r.cells] for r in t.rows]
print(out)
