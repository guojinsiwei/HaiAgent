from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor
from docx.oxml.ns import qn
from docx.enum.text import WD_BREAK

base = Path(__file__).resolve().parent
doc = Document(base / 'HaiAgent团队研发日志_两周合并版.docx')
title = doc.paragraphs[0].text
table_template = deepcopy(doc.tables[0]._tbl)
for el in list(doc._element.body):
    if el.tag != qn('w:sectPr'):
        doc._element.body.remove(el)

def para(value, size=12, bold=False, style=None):
    p = doc.add_paragraph(style=style)
    p.paragraph_format.line_spacing = 1.35
    p.paragraph_format.space_after = Pt(8)
    p.paragraph_format.keep_with_next = bold
    r = p.add_run(value)
    r.font.name = '宋体'
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = RGBColor(0,0,0)
    r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), '黑体' if bold else '宋体')
    return p

def roles(values):
    el = deepcopy(table_template)
    doc._element.body.insert(len(doc._element.body)-1, el)
    table = doc.tables[-1]
    for row, value in zip(table.rows[1:], values):
        p = row.cells[1].paragraphs[0]
        p.runs[0].text = value
        for r in p.runs[1:]:
            r.text = ''

para(title,18,True,'Title')
para('2026 年 10 月 19 日至 10 月 25 日',13,True)
para('进度',13,True)
para('本周围绕智能体在工具调用中反复尝试却没有进展的问题，开展 HLD 语义规划实验。规划器根据任务目标提出可行路线，遇到停滞时结合向导分析切换路线，任务结束前由 Critic 检查交付物。团队在终端、代码修复和应用任务上与 Recuris 开展对照实验，并整理结果向老师汇报 HLD 方案。')
para('根据老师提出的计算机视觉方向建议，团队开始将 HLD 迁移到桌面 GUI 任务。桌面原型 SUZ 接入 OpenCUA，通过操作前后的截图判断进展，支持在反复点击无效时尝试其他操作路径。10 月 23 日完成脚本驱动的离线演示，五个角色协作完成 1 次路线切换，保留 2 条任务内记忆。25 日开始开展 OSWorld 多步桌面预检。')
para('人员分工',13,True)
roles([
    '负责 HLD 语义规划、实验设计和方案汇报，推进 SUZ 桌面原型。',
    '负责评测环境、题单、对照实验运行及结果汇总。',
    '负责 DSH、Recuris 和 TACO 对比方法的复现与适配。',
])
doc.add_page_break()
para('2026 年 10 月 26 日至 11 月 1 日',13,True)
para('进度',13,True)
para('本周继续进行 SUZ 桌面预检。10 月 26 日，在同一项两步任务中，OpenCUA 基线和 SUZ 均完成任务：基线执行 11 个基础动作、发起 12 次模型请求，SUZ 执行 7 个动作、发起 19 次请求。这个样例中，SUZ 减少了动作数，同时增加了模型调用次数。同期源码入库核验中，HLD 语义规划与集成测试通过 27 项，SUZ 修订版控制层测试通过 15 项。')
para('评测准备方面，整理了 OSWorld、WebArena 和 AndroidWorld 的评测入口与任务材料。10 月 31 日至 11 月 1 日补齐转向 CV 之前的 CLI 历史源码，鲁天昱随后在个人分支补交了第 6 至 8 周的 DSH、Recuris 和 TACO 对比材料，供后续方法对照和实验结果核查使用。')
para('人员分工',13,True)
roles([
    '负责 HLD 与 SUZ 方法调整、桌面实验设计及结果分析。',
    '负责桌面评测环境、任务运行、评分与调用开销汇总。',
    '负责对比方法适配，补交 DSH、Recuris 和 TACO 对比材料。',
])
out = base / 'HaiAgent团队研发日志_分周版.docx'
doc.save(out)
print(out)
