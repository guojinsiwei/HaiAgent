from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Reuse the existing source-derived styles and table helpers, without executing
# the prior expanded document body or saving its output.
helpers=(ROOT/'build_document.py').read_text(encoding='utf-8').split("doc.core_properties.title=")[0]
exec(compile(helpers,'source_derived_helpers','exec'),globals())
OUT=ROOT/'2026年baseline论文汇总_样例格式.docx'
papers=sorted(data['papers'],key=lambda p: p['name']!='TACO')
original_doc=Document(SOURCE)
original_taco=[r.cells[1].text for r in original_doc.tables[0].rows[1:]]

for item in papers:
    p=ptext()
    p.paragraph_format.keep_with_next=True
    name=item['name']+('（原名 ProcMEM）' if item.get('alias') else '')
    runfont(p.add_run(name+'  '),14,True,latin='Arial')
    link(p,'论文',item['paper'],11)
    conf=item['conference'].split()[0]
    if item['status']=='已录用':
        meeting='列入 '+conf+' 2026 主会清单（已录用，计划 2026 年 12 月）'
    else:
        month='4' if conf=='ICLR' else '7'
        meeting='发表于 '+conf+' 2026 主会（2026 年 '+month+' 月）'
    runfont(p.add_run('  '+meeting+'；'+item['method']))
    blank=ptext()
    blank.paragraph_format.space_after=Pt(0)
    blank.paragraph_format.line_spacing=1
    blank.paragraph_format.keep_with_next=True
    label=ptext('所测的Benchmark：')
    label.paragraph_format.space_after=Pt(4)
    label.paragraph_format.keep_with_next=True
    table=benchmark_table(item['bench'])
    table_cell(table.rows[0].cells[0],'名称',True,True)
    if item['name']=='TACO':
        for row,desc in zip(table.rows[1:],original_taco):
            table_cell(row.cells[1],desc)
    # Keep each short paper block intact while allowing normal downward flow.
    for row in table.rows[:-1]:
        for cell in row.cells:
            for para in cell.paragraphs:
                para.paragraph_format.keep_with_next=True
    ptext()

doc.core_properties.title='2026年baseline论文汇总'
doc.core_properties.subject='论文与所测Benchmark'
doc.core_properties.author=''
doc.core_properties.last_modified_by=''
for root in [doc._element,doc.styles.element]:
    for color in root.findall('.//'+qn('w:color')):
        color.attrib.clear(); color.set(qn('w:val'),'000000')
    for border in root.findall('.//'+qn('w:pBdr')):
        border.getparent().remove(border)
    for shade in root.findall('.//'+qn('w:shd')):
        shade.attrib.clear(); shade.set(qn('w:val'),'clear'); shade.set(qn('w:fill'),'FFFFFF')
doc.save(OUT)
editable={'word/document.xml','word/_rels/document.xml.rels','word/styles.xml','word/settings.xml','docProps/core.xml','[Content_Types].xml'}
with ZipFile(SOURCE) as z:
    original={n:z.read(n) for n in z.namelist() if not n.endswith('/')}
with ZipFile(OUT) as z:
    generated={n:z.read(n) for n in z.namelist() if not n.endswith('/')}
for name,blob in original.items():
    if name not in editable: generated[name]=blob
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
    for name,blob in generated.items(): z.writestr(name,blob)
assert sha256(SOURCE.read_bytes()).hexdigest()==EXPECTED
check=Document(OUT)
assert len(check.tables)==10
assert sum(len(t.rows)-1 for t in check.tables)==38
assert check.paragraphs[0].text.startswith('TACO')
assert not check._element.findall('.//'+qn('w:br')+'[@'+qn('w:type')+'="page"]')
print(OUT)
