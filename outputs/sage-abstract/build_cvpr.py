from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.section import WD_SECTION_START
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

OUT = Path(__file__).resolve().parent
TITLE = 'SAGE: Experience-Guided Semantic Exploration for GUI Agents'
ABSTRACT = (
    'Complex graphical user interface (GUI) tasks require agents to explore solution routes '
    'and recover from failed interactions. Action-level trial and error can repeatedly revisit '
    'ineffective strategies when previous feedback is poorly understood. We introduce SAGE '
    '(Semantic Exploration Guided by Experience), a framework that adapts solution routes '
    'and reasoning workflows through interaction experience. SAGE interprets screenshots '
    'and feedback as task-relevant semantic context, maintaining route hypotheses with '
    'expected progress signals and abandonment conditions. It distills completed interactions '
    'into conditional experience records to guide subsequent decisions. Starting from a '
    'single solver, SAGE further evolves a bounded graph of specialized roles for planning, '
    'monitoring, and action revision without updating model parameters. In a preliminary '
    '150-task OSWorld study combining online adaptation and held-out evaluation, SAGE '
    'achieves an aggregate success rate of 57.3%, compared with 40.7% for the single-solver '
    'baseline. These results support experience-guided semantic exploration and workflow '
    'adaptation for GUI task execution.'
)
doc = Document()
for style in doc.styles:
    for border in list(style.element.iter(qn('w:pBdr'))):
        border.getparent().remove(border)
for name in ['Normal', 'Title', 'Heading 1']:
    style = doc.styles[name]
    style.font.name = 'Times New Roman'
    style.font.color.rgb = RGBColor(0, 0, 0)
    fonts = style.element.get_or_add_rPr().find(qn('w:rFonts'))
    for key in list(fonts.attrib):
        if 'theme' in key.lower():
            del fonts.attrib[key]
    fonts.set(qn('w:ascii'), 'Times New Roman')
    fonts.set(qn('w:hAnsi'), 'Times New Roman')
normal = doc.styles['Normal']
normal.font.size = Pt(10)
normal.paragraph_format.line_spacing = 1.0
normal.paragraph_format.space_before = Pt(0)
normal.paragraph_format.space_after = Pt(0)
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
sec.top_margin, sec.bottom_margin = Inches(1.375), Inches(1.125)
sec.left_margin = sec.right_margin = Inches(0.8125)
title = doc.add_paragraph(TITLE, style='Title')
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.paragraph_format.space_before = Pt(0)
title.paragraph_format.space_after = Pt(24)
title.paragraph_format.line_spacing = 1.0
for run in title.runs:
    run.font.size, run.font.bold = Pt(14), True

two = doc.add_section(WD_SECTION_START.CONTINUOUS)
cols = two._sectPr.find(qn('w:cols'))
cols.set(qn('w:num'), '2')
cols.set(qn('w:space'), '450')
cols.set(qn('w:equalWidth'), '1')
# A continuous section keeps the title spanning both columns.
heading = doc.add_paragraph('Abstract', style='Heading 1')
heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
heading.paragraph_format.space_before = Pt(0)
heading.paragraph_format.space_after = Pt(12)
for run in heading.runs:
    run.font.size, run.font.bold = Pt(12), True
body = doc.add_paragraph()
body.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
body.paragraph_format.first_line_indent = Inches(0)
run = body.add_run(ABSTRACT + ' ')
run.italic = True
run = body.add_run('Code repository: ')
run.italic = True
run = body.add_run('[Repository URL]')
run.italic = True
body.add_run('.').italic = True
# Explicitly reserve the second column for the future paper body.
gap = doc.add_paragraph()
gap.paragraph_format.space_before = Pt(24)
gap.add_run().add_break(WD_BREAK.COLUMN)
doc.core_properties.title = TITLE
doc.core_properties.subject = 'CVPR-style title and abstract'
doc.core_properties.author = ''
doc.core_properties.last_modified_by = ''
dest = OUT / 'SAGE-CVPR-Abstract.docx'
doc.save(dest)
check = Document(dest)
assert '[Repository URL]' in '\n'.join(p.text for p in check.paragraphs)
assert 'ZH' not in ABSTRACT
print(dest)
print('Abstract words:', len(ABSTRACT.split()))
