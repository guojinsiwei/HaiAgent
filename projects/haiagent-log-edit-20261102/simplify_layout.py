from pathlib import Path
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

base = Path(__file__).resolve().parent
path = base / 'HaiAgent团队研发日志_润色版.docx'
doc = Document(path)
doc.paragraphs[1].runs[1].text = ''
for section in doc.sections:
    for header in (section.header, section.first_page_header, section.even_page_header):
        for child in list(header._element):
            header._element.remove(child)
        header._element.append(OxmlElement('w:p'))
    for footer in (section.footer, section.first_page_footer, section.even_page_footer):
        for p in footer.paragraphs:
            for run in p.runs:
                run.text = ''

for table in doc.tables:
    for row in table.rows:
        for cell in row.cells:
            props = cell._tc.get_or_add_tcPr()
            for shade in list(props.findall(qn('w:shd'))):
                props.remove(shade)
            shade = OxmlElement('w:shd')
            shade.set(qn('w:val'), 'clear')
            shade.set(qn('w:fill'), 'FFFFFF')
            props.append(shade)
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.color.rgb = RGBColor(0,0,0)
doc.save(path)
print(path)
