from pathlib import Path
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement
from copy import deepcopy

base = Path(__file__).resolve().parent.parent
doc = Document(base / 'Delta自进化尝试与挑战-一页版.docx')
assert len(doc.tables) == 1 and len(doc.tables[0].rows) == 6
table = doc.tables[0]
before = doc.paragraphs
assert before[1].text == '两项核心挑战'
data = [
 ('学习复核时机（R5–R5.1）', '固定间隔复核容易打断正常探索，也可能错过停滞信号。我们尝试根据近期工具操作和任务进展动态调整复核时机。回放历史轨迹时，动态策略和固定阈值首次改变决策的时点完全相同。'),
 ('引导路线选择（R8.1）', '智能体察觉进展停滞后，仍会反复尝试同一种解法。我们结合当前假设和执行反馈，建议它深入检验原假设或比较其他路线。多数建议没有落实到工具操作，能追踪到的后续行动也都沿用了原路线。'),
 ('从同一起点分叉（R9）', '为了判断选路对成败的影响，我们还原相同的工作区和上下文，分别让智能体继续原路线、深挖当前假设或比较替代路线。三种做法在每道题上的最终得分都相同，无法据此判断何时应当换路。'),
 ('自动生成探索工作流（R10–R11）', '单次建议难以约束后续行动。我们让模型根据历史任务的成败生成规则，决定何时拆解目标、比较路线、换路和复核。在最初的 24 道配对题中，原版未解决的 9 道题，R11 也全部未通过。'),
 ('跨基准迁移（R12）', '不同任务使用的工具差异很大，却可能遇到相似的困境。我们根据目标、假设、预期和实际进展匹配情境，用历史成败调整特征权重。离线回放中，从 SWE-Gym 迁移到 AppWorld 的建议均与原策略打平，反向迁移未触发建议。')
]
for head,content in data:
    node = OxmlElement('w:p')
    table._tbl.addprevious(node)
    p = Paragraph(node,doc._body)
    p.style = 'Normal'
    p.paragraph_format.keep_together = True
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.line_spacing = Pt(19)
    lead = p.add_run(head)
    lead._r.insert(0,deepcopy(before[2].runs[0]._r.rPr))
    p.add_run('　'+content)
table._tbl.getparent().remove(table._tbl)
before[1].paragraph_format.space_before = Pt(5)
out=base/'Delta自进化尝试与挑战-一页段落版.docx'
doc.save(out)
check=Document(out)
assert not check.tables and len(check.paragraphs) == 9 and [p.text for p in check.paragraphs[6:]] == [p.text for p in before[1:]]
print(out, out.stat().st_size)
