from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

OUT = Path(__file__).resolve().parent
TITLE = 'SAGE: Experience-Guided Semantic Exploration for GUI Agents'
ABSTRACT = (
    'Complex graphical user interface (GUI) tasks require agents to interpret changing interfaces, '
    'maintain progress toward task goals, and recover from unsuccessful interactions. Action-level '
    'trial and error can repeatedly revisit an ineffective strategy when agents lack an explicit '
    'account of why previous attempts failed. We introduce SAGE (Semantic Exploration Guided by '
    'Experience), an experience-driven semantic exploration framework that jointly adapts solution '
    'routes and reasoning workflows. SAGE interprets screenshots and interaction feedback in '
    'relation to task goals, organizing exploration around explicit route hypotheses, expected '
    'progress signals, and conditions for abandoning unproductive directions. It distills completed '
    'interactions into conditional experience records, allowing subsequent decisions to account for '
    'observed outcomes and their applicability. Beyond adapting individual decisions, SAGE learns '
    'from execution traces to revise its reasoning workflow. Starting from a single action-solving '
    'node, it evolves a bounded graph of specialized roles, adjusting their composition and conditional '
    'invocation to support planning, progress monitoring, and action revision. This adaptation operates '
    'through experience and workflow updates without modifying the underlying language model\'s '
    'parameters. In a preliminary 150-task OSWorld study combining online adaptation and held-out '
    'evaluation, SAGE achieves an aggregate success rate of 57.3%, compared with 40.7% for the '
    'single-solver baseline. These results support experience-driven semantic exploration and '
    'adaptive reasoning workflows as a promising approach to complex GUI task execution.'
)

doc = Document()
for style in doc.styles:
    for border in list(style.element.iter(qn('w:pBdr'))):
        border.getparent().remove(border)
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)
sec.top_margin = sec.bottom_margin = Inches(1)
sec.left_margin = sec.right_margin = Inches(1)
for name in ['Normal', 'Title', 'Heading 1']:
    style = doc.styles[name]
    style.font.name = 'Times New Roman'
    fonts = style.element.get_or_add_rPr().find(qn('w:rFonts'))
    for key in list(fonts.attrib):
        if 'theme' in key.lower():
            del fonts.attrib[key]
    fonts.set(qn('w:ascii'), 'Times New Roman')
    fonts.set(qn('w:hAnsi'), 'Times New Roman')
    style.font.color.rgb = RGBColor(0, 0, 0)
doc.styles['Normal'].font.size = Pt(12)
doc.styles['Normal'].paragraph_format.line_spacing = 1.15
doc.styles['Normal'].paragraph_format.space_after = Pt(0)

title = doc.add_paragraph(TITLE, style='Title')
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.paragraph_format.space_after = Pt(24)
title.paragraph_format.line_spacing = 1.05
title.paragraph_format.keep_with_next = True
for run in title.runs:
    run.font.size = Pt(18)
    run.font.bold = True

heading = doc.add_paragraph('Abstract', style='Heading 1')
heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
heading.paragraph_format.space_before = Pt(0)
heading.paragraph_format.space_after = Pt(10)
for run in heading.runs:
    run.font.size = Pt(12)
    run.font.bold = True

body = doc.add_paragraph(ABSTRACT)
body.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
body.paragraph_format.widow_control = True
doc.core_properties.title = TITLE
doc.core_properties.subject = 'Paper title and abstract'
doc.core_properties.author = ''
doc.core_properties.last_modified_by = ''
dest = OUT / 'SAGE-Title-and-Abstract.docx'
doc.save(dest)
check = Document(dest)
assert [p.text for p in check.paragraphs] == [TITLE, 'Abstract', ABSTRACT]
assert 'ZH' not in ABSTRACT
print(dest)
print('Abstract words:', len(ABSTRACT.split()))
