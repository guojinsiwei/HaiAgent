from copy import deepcopy
from pathlib import Path
from docx import Document
from docx.text.paragraph import Paragraph
from docx.table import Table
from docx.shared import Pt

base = Path(__file__).resolve().parent
source = Path(r'C:/Users/54177/Desktop/中级实训日志.docx')
doc = Document(source)
original_paragraphs = [p.text for p in doc.paragraphs]
original_tables = [[[c.text for c in r.cells] for r in t.rows] for t in doc.tables]
image_count = len(doc.inline_shapes)
templates = {key:deepcopy(doc.paragraphs[i]._p) for key,i in [('date',16),('heading',17),('body',18)]}
table_template = deepcopy(doc.tables[-1]._tbl)
if not doc.paragraphs[-1].text and not doc.paragraphs[-1]._p.xpath('.//w:drawing'):
    trailing = doc.paragraphs[-1]
    trailing.paragraph_format.space_before = Pt(0)
    trailing.paragraph_format.space_after = Pt(0)
    trailing.paragraph_format.line_spacing = Pt(1)
    for r in trailing.runs:
        r.font.size = Pt(1)

def paragraph(kind,value):
    el = deepcopy(templates[kind])
    p = Paragraph(el,doc._body)
    p.runs[0].text = value
    for run in p.runs[1:]:
        run.text = ''
    doc._element.body.insert(len(doc._element.body)-1,el)

def week(date,progress,roles):
    page_break = doc.add_page_break()
    page_break.paragraph_format.space_before = Pt(0)
    page_break.paragraph_format.space_after = Pt(0)
    page_break.paragraph_format.line_spacing = Pt(1)
    for r in page_break.runs:
        r.font.size = Pt(1)
    paragraph('date',date)
    paragraph('heading','进度')
    for value in progress:
        paragraph('body',value)
    paragraph('heading','人员分工')
    el = deepcopy(table_template)
    doc._element.body.insert(len(doc._element.body)-1,el)
    table = Table(el,doc._body)
    for row,value in zip(table.rows[1:],roles):
        p = row.cells[1].paragraphs[0]
        p.runs[0].text = value
        for run in p.runs[1:]:
            run.text = ''

week('2026 年 11 月 9 日至 11 月 15 日',[
    '本周整理上一轮 OSWorld 消融实验，核对工程补测、原始评分和版本记录，并据此完善正式批量实验方案。将训练过程与冻结测试分开，检查各方法的学习题单、候选评估次数和测试预算，明确方法比较与机制消融各自需要控制的条件。',
    '对照方法扩展到 VLAA-GUI、Agent S3、AFlow 和 ADAS，推进 OSWorld、VAB-WebArena-Lite 及 MiniWoB 等环境接入，并加入 WebGames。将部分任务部署到新服务器和 CubeStudio，完成跨机方法调用、私有网站、GUI 操作及官方评分的预检与实际运行。同步排查启动、登录、动作格式和评分依赖故障，保留失败记录与费用，分别统计执行占位和真实解题进展。',
    '围绕 ZH_B 的完成核验和工作流发布开展专项审查。对照旧无 Critic 版本的同题成绩与费用，发现成功率略有提高，但调用成本明显增加；历史版本同时存在其他差异，继续保留独立消融需求。修复补证回执、学习接续目录、完成答案交接和发布前置条件检查，完成回归与两平台历史前缀核验，并整理修复交付包。',
    '论文方面，将经验驱动探索方法整理为 SAGE，修订方法章节，说明视觉反馈、条件经验、路线调整与工作流进化之间的关系。制作可编辑总览图和机制图，整理相关工作、基线论文及 CVPR 模板。实验逐步扩展到 GLM、GPT 和 Gemini，开始按方法、基准与模型核对成功率及评分覆盖情况。',
],[
    '负责 SAGE 方法与 ZH_B 机制审查、实验设计、论文方法稿及机制图整理。',
    '负责多机评测部署、环境与运行故障排查，汇总逐题评分和费用。',
    '负责基线论文、benchmark 与配置对比材料整理，协助核对方法适配差异。',
])

week('2026 年 11 月 16 日至 11 月 22 日',[
    '本周继续补齐多模型、多方法的实验覆盖。按已有有效评分数量安排新题补位，重点补充同题中缺少的方法组合。核查两台服务器与 CubeStudio 的实际回包、GUI 操作和终态记录，隔离长期卡住的任务；发现 Cube 部分标为 VLAA-GUI 的任务实际调用 ZH_B 入口后，将这批结果标记并排除出对应基线统计。',
    '重新审计 GLM、GPT、Gemini 在各基准上的成绩，修正遗漏 GPT 的 OSWorld 结果和低估 GLM 历史实验规模的问题。除各方法的有效评分成功率外，增加共同有成绩题目上的比较，整理逐模型、逐基准的论文汇总表。Gemini 存在不同版本混合记录，表中注明来源和范围；共同题目不足的组合继续保留缺口。',
    '完成 SAGE 引言的逐段修订，围绕重复探索、视觉反馈和经验适用条件组织论证，并据此起草中文实验章节。主实验比较 SAGE 与四种基线在 OSWorld-Verified、VAB-WebArena-Lite 和 WebGames 上的表现；消融按基础智能体、加入任务内记忆、加入探索机制、加入工作流自进化四级配置展开。表格与正文结构已形成，完整可比成绩和差值留待核实后填写。',
    '进一步讨论自进化方法的实验公平性，梳理公共开发题、独立测试题和候选选择之间的关系。明确固定框架也应有合理的开发机会，同时记录开发评估次数、学习费用与测试开销，避免把额外计算或版本差异直接归因于进化机制。整理服务器闲置资源和历史实验文件，为后续核验与结果归档保留空间。',
],[
    '负责 SAGE 引言与实验章节修订、共同题结果分析及自进化对照设计。',
    '负责运行维护、缺失组合核查与故障隔离，整理评分覆盖和费用记录。',
    '负责基线与相关工作材料核对，协助整理比较条件和实验汇总表。',
])

out = base/'中级实训日志_更新至11月22日.docx'
doc.save(out)
assert [p.text for p in doc.paragraphs[:len(original_paragraphs)]] == original_paragraphs
assert len(doc.inline_shapes) == image_count
for i,old in enumerate(original_tables):
    assert [[c.text for c in r.cells] for r in doc.tables[i].rows] == old
print(out)
