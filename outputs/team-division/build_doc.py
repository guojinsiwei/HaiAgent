from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parent
OUT = ROOT / '项目分工安排.docx'
doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin, sec.bottom_margin = Cm(2.1), Cm(2.1)
sec.left_margin, sec.right_margin = Cm(2.4), Cm(2.4)

def fontset(style, name, size):
    style.font.name = name
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor(0, 0, 0)
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn('w:rFonts'))
    if fonts is not None:
        for attr in list(fonts.attrib):
            del fonts.attrib[attr]
        for attr in ('ascii', 'hAnsi', 'eastAsia', 'cs'):
            fonts.set(qn('w:' + attr), name)

for style in doc.styles:
    if style.type in (1, 2):
        fontset(style, '宋体', 12)
for name, size in [('Title', 20), ('Heading 1', 14), ('Heading 2', 12)]:
    fontset(doc.styles[name], '黑体', size)
    doc.styles[name].font.bold = False

normal = doc.styles['Normal'].paragraph_format
normal.line_spacing = Pt(21)
normal.space_after = Pt(6)
normal.first_line_indent = Pt(24)
normal.widow_control = True
for name in ['Heading 1', 'Heading 2']:
    fmt = doc.styles[name].paragraph_format
    fmt.space_before, fmt.space_after = Pt(12), Pt(7)
    fmt.line_spacing = Pt(21)
    fmt.keep_with_next = True
    fmt.first_line_indent = Pt(0)

def para(text):
    p = doc.add_paragraph(text)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return p

def heading(text):
    return doc.add_paragraph(text, 'Heading 1')

title = doc.add_paragraph('智能体项目分工安排', 'Title')
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.paragraph_format.space_after = Pt(14)
title.paragraph_format.first_line_indent = Pt(0)
para('接下来我们按这份分工推进。我（李泽昊）主要负责研究思路、核心方法实现和实验分析；霍彦凯主要负责跑 benchmark 的自动化脚本和实验管理；鲁天昱主要负责对比算法的复现与接入。遇到问题一起讨论，各自负责的代码和结果由本人先检查。')
para('目前重点放在 KZ 接入 DeepSeek Harness（DSH）后的版本，主要围绕任务内记忆、探索策略和上下文处理继续改进。实验先接着做 Terminal-Bench 2.0，旧版 BestFGS、HAIAgent 和已有实验记录保留作参考。')

heading('李泽昊负责研究思路和核心方法')
para('我来梳理项目要解决的问题，结合相关工作和现有失败案例提出改进方案。优先看智能体为什么反复尝试无效操作、什么时候需要换思路，以及已有记忆能否真正影响后续行动，确定每轮要验证的具体问题。')
para('核心方法由我实现和修改，包括任务内记忆、停滞判断、探索策略、结构化上下文及子目标检查。先把关键流程跑通，留下能说明机制是否生效的测试和日志，再交给霍彦凯接入批量实验。')
para('我负责确定对比组、消融设置和主要指标。结果出来后，结合逐题记录分析哪些改动有效、哪些带来额外开销，再决定下一步修改。方法说明、实验结论和最终报告由我主笔，队友补充各自负责部分的材料。')

heading('霍彦凯负责实验脚本和运行管理')
para('接着现有 Terminal-Bench 2.0 脚本完善批量运行流程，把题目准备、环境检查、任务启动、并发控制、日志保存和评分串起来。先用少量题检查整套流程，再按确定的题单和配置运行。')
para('统一记录每轮使用的代码版本、模型、题单和预算，整理请求次数、token 用量、耗时与费用。补齐中断后的状态检查和恢复处理，避免重复启动已经完成的任务；评分环节出错时，优先保留原提交并重新评分。')
para('每轮结束后整理逐题结果和汇总表，分别列出官方评分、运行异常和缺失结果。交付内容包括可重复运行的脚本、配置说明、原始日志和结果表，保证我们能查清每个数字对应哪一次运行。')

heading('鲁天昱负责对比算法复现')
doc.paragraphs[-1].paragraph_format.page_break_before = True
para('先整理原生 DSH、Recuris 和 TACO 的实现与现有适配代码，核对论文或官方代码中的关键机制，记录来源版本、参数和运行条件。已有代码从核对和补齐做起，有差异的地方写清楚。')
para('Recuris 先按项目已有的冻结版本推进，检查目标更新、记忆检索和验证流程；TACO 先按题内演化版本推进，检查输出过滤、压缩规则更新和原文恢复。跨题学习等当前关闭的机制在复现说明中明确标出，实验中使用准确的版本名称。')
para('把对比算法接入共同的 DSH 运行框架，与霍彦凯一起核对输入、输出和日志格式。各组按同一轮实验约定使用相同模型、题单、预算和评分方式，辅助模型调用也计入开销。发现适配改变了原方法行为时，先说明影响，再共同决定怎么处理。')
para('交付可运行的对比算法、环境与参数说明，以及关键机制的检查记录。跑出异常结果后，负责排查是否存在复现遗漏、接口问题或参数差异，补充有代表性的运行案例，供后续分析使用。')

heading('三个人怎么配合')
para('每轮开始前，我先写清楚这轮要验证的改动、需要哪些对比组和消融组。鲁天昱确认对比算法的版本和设置，霍彦凯固定题单、运行配置及结果目录。算法尚未接好或评分流程有问题时，先做小规模检查。')
para('正式运行期间，霍彦凯集中整理运行问题。环境、调度和评分问题由他先处理；对比算法问题交给鲁天昱；KZ 的策略和核心逻辑问题由我处理。需要改动代码或参数时，单独记录版本，已有结果保留。')
para('一轮结束后，先一起检查结果是否完整，再看通过率和成本。挑出有代表性的成功与失败案例，核对记忆、探索等机制实际做了什么。需要补跑的题目、原因和设置另列清单，三个人确认后再安排。')
para('近期先完成三件事：我整理 KZ 当前的主要问题和下一轮改动；霍彦凯补齐批量运行、状态检查及结果汇总脚本；鲁天昱核对 DSH、Recuris 和 TACO 的运行版本。三部分接通后做一轮小规模试跑，再开展正式对比。')

doc.core_properties.title = '智能体项目分工安排'
doc.core_properties.author = '李泽昊'
doc.core_properties.subject = '李泽昊 霍彦凯 鲁天昱 项目分工'
doc.core_properties.keywords = ''
doc.core_properties.comments = ''
doc.save(OUT)

# Remove template theme colors and unused font declarations as well as active ones.
with ZipFile(OUT) as z:
    files = {n: z.read(n) for n in z.namelist()}
ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
for name, data in list(files.items()):
    if not name.startswith('word/') or not name.endswith('.xml'):
        continue
    root = etree.fromstring(data)
    for e in root.findall('.//w:pBdr', ns):
        e.getparent().remove(e)
    for e in root.findall('.//w:color', ns):
        e.attrib.clear()
        e.set(qn('w:val'), '000000')
    for e in root.findall('.//w:rFonts', ns):
        chosen = e.get(qn('w:eastAsia')) or e.get(qn('w:ascii'))
        chosen = '黑体' if chosen == '黑体' else '宋体'
        e.attrib.clear()
        for attr in ('ascii', 'hAnsi', 'eastAsia', 'cs'):
            e.set(qn('w:' + attr), chosen)
    for e in root.findall('.//a:latin', ns) + root.findall('.//a:ea', ns) + root.findall('.//a:cs', ns) + root.findall('.//a:font', ns):
        e.set('typeface', '宋体')
    files[name] = etree.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)
with ZipFile(OUT, 'w', ZIP_DEFLATED) as z:
    for name, data in files.items():
        z.writestr(name, data)
print(OUT)
print('Characters:', sum(len(p.text) for p in doc.paragraphs))
