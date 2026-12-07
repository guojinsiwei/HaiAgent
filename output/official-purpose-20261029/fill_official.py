from pathlib import Path
from copy import deepcopy
from io import BytesIO
import hashlib,json,shutil
from docx import Document
from docx.oxml.ns import qn

w=Path(__file__).resolve().parent
standalone=Path(r'C:\Users\54177\Desktop\1_报销\01报销文档\大创API费用报销用途说明.docx')
combined=Path(r'C:\Users\54177\Desktop\1_报销\报销清单(1).docx')
targets=[standalone,combined]
source_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
for p in targets:
 backup=w/('修改前-'+p.name)
 if not backup.exists():shutil.copyfile(p,backup)

doc=Document(w/'官方模板.docx')
ps=list(doc.paragraphs)
def fill(p,text):
    exemplar=next((r for r in p.runs if r._r.rPr is not None),None)
    rp=deepcopy(exemplar._r.rPr) if exemplar is not None else None
    for c in list(p._p):
        if c.tag!=qn('w:pPr'):p._p.remove(c)
    r=p.add_run(text)
    if rp is not None:
        for high in rp.findall(qn('w:highlight')):rp.remove(high)
        r._r.insert(0,rp)

fill(ps[3],'粟瑞峰小组   导师：吴炜滨   报销：API服务费')
content=[
    '本次报销用于“细粒度可控语音合成技术研究”大创项目的API服务费用，由项目成员李泽昊（学号23303040）先行垫付。DeepSeek及TaoToken两个账号用于提示词设计与调试、文本语义和情感分析、SSML/XML韵律脚本生成测试及原型系统接口联调，为语音合成的停顿、重音和语速控制提供支持。',
    'DeepSeek按已消耗金额5466.05元核算；TaoToken 8601账号644元、8991账号2426元，共8536.05元。8991发票票面2441元中未消耗的15元余额已扣除，本次范围外新增充值不计入。',
    '本次费用均用于该项目研究，发票、订单、支付记录、官网收费标准及消耗证明已附。'
]
fill(ps[5],content[0])
from docx.text.paragraph import Paragraph
last=ps[5]
for text in content[1:]:
    clone=deepcopy(ps[5]._p);last._p.addnext(clone);last=Paragraph(clone,ps[5]._parent);fill(last,text)
fill(ps[13],'                            2026年10月29日 ')
# Every unchanged template paragraph, including title, authenticity declaration
# and signature positions, retains its exact OOXML.
original=Document(w/'官方模板.docx')
for i in [0,1,2,4,6,7,8,9,10,11,12]:
    assert ps[i]._p.xml==original.paragraphs[i]._p.xml,(i,'template paragraph changed')
assert doc.sections[0]._sectPr.xml==original.sections[0]._sectPr.xml
purpose=w/standalone.name;doc.save(purpose)

# Replace only the final purpose section in the existing 46-page combined list.
merged=Document(combined)
body=merged._element.body
boundaries=[i for i,c in enumerate(body) if c.tag==qn('w:p') and c.find('./'+qn('w:pPr')+'/'+qn('w:sectPr')) is not None]
assert boundaries
last_boundary=boundaries[-1]
assert any('中山大学财务报销情况说明书' in ''.join(c.itertext()) for c in list(body)[last_boundary+1:])
for c in list(body)[last_boundary+1:]:body.remove(c)
# Isolate imported paragraph styles so the merged document cannot override the
# official template title and body style definitions.
style_ids={s.style_id:'officialPurpose_'+s.style_id for s in doc.styles}
for s in doc.styles:
    clone=deepcopy(s.element);clone.set(qn('w:styleId'),style_ids[s.style_id])
    for tag in ['basedOn','next','link']:
        el=clone.find(qn('w:'+tag))
        if el is not None and el.get(qn('w:val')) in style_ids:el.set(qn('w:val'),style_ids[el.get(qn('w:val'))])
    name=clone.find(qn('w:name'))
    if name is not None:name.set(qn('w:val'),'OfficialPurpose '+name.get(qn('w:val')))
    clone.attrib.pop(qn('w:default'),None)
    merged.styles.element.append(clone)
for child in doc._element.body:
    clone=deepcopy(child)
    for el in clone.iter():
        if el.tag in [qn('w:pStyle'),qn('w:rStyle'),qn('w:tblStyle')]:
            val=el.get(qn('w:val'))
            if val in style_ids:el.set(qn('w:val'),style_ids[val])
    if clone.tag==qn('w:p'):
        pr=clone.get_or_add_pPr()
        if pr.find(qn('w:pStyle')) is None:
            from docx.oxml import OxmlElement
            st=OxmlElement('w:pStyle');st.set(qn('w:val'),style_ids[doc.styles['Normal'].style_id]);pr.insert(0,st)
    body.append(clone)
out=w/combined.name;merged.save(out)
assert len(Document(out).inline_shapes)==57
assert [s._inline.xml for s in Document(out).inline_shapes]==[s._inline.xml for s in Document(combined).inline_shapes]
(w/'artifact.md').write_text(json.dumps({'reference':str(w/'官方模板.docx'),'design_authority':'user supplied official DOC template','preserve':'title font 方正小标宋简体 18 pt and underline; original paragraphs/spacing/indents, school authenticity wording, signature labels and alignment; original page margins','filled_slots':['group/advisor/expense','purpose and actual consumption amounts','date'],'unchanged_template_paragraphs_verified':[0,1,2,4,6,7,8,9,10,11,12]},ensure_ascii=False,indent=2),encoding='utf-8')
(w/'核验.json').write_text(json.dumps({'source_hashes':source_hashes,'standalone_output':str(purpose),'combined_output':str(out),'images_preserved':57,'template_title_and_signatures_xml_identical':True,'amount':8536.05},ensure_ascii=False,indent=2),encoding='utf-8')
print('按官方模板填写完成，合并清单末尾说明页已替换。')
