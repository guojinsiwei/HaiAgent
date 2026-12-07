from pathlib import Path
from copy import deepcopy
from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
import json,hashlib

w=Path(__file__).resolve().parent
template=Path(r'C:\Users\54177\Documents\ChatGPT\mcts\output\official-purpose-20261029\官方模板.docx')
d=Document(template);original=Document(template);ps=list(d.paragraphs)

def fill(p,value):
    exemplar=next((r for r in p.runs if r._r.rPr is not None),None)
    rp=deepcopy(exemplar._r.rPr) if exemplar is not None else None
    for child in list(p._p):
        if child.tag!=qn('w:pPr'):p._p.remove(child)
    run=p.add_run(value)
    if rp is not None:
        for el in rp.findall(qn('w:highlight')):rp.remove(el)
        run._r.insert(0,rp)

fill(ps[3],'粟瑞峰小组   导师：吴炜滨   报销：项目研究服务费')
body=[
    '本次申请报销“细粒度可控语音合成技术研究”大创项目研究过程中发生的DeepSeek API服务费、AutoDL高性能计算服务费及ChatGPT订阅费用，相关费用由项目负责人粟瑞峰（学号24336106）先行垫付。',
    'DeepSeek API和ChatGPT用于提示词设计与对比测试、文本语义和情感分析、SSML/XML韵律脚本生成与校验，以及原型系统接口调试。AutoDL用于租用GPU计算资源，开展语音合成模型的训练、调试及推理测试，支持停顿、重音和语速等细粒度控制效果的验证。',
    '本次费用为DeepSeek 373.63元、AutoDL 258.69元、ChatGPT 136.25元，合计768.57元。上述费用用于本项目研究，相关票据及支付、订单和用量凭证随报销材料提交；未消耗的预存余额及项目研究范围外的费用不计入本次报销。'
]
fill(ps[5],body[0]);last=ps[5]
for value in body[1:]:
    clone=deepcopy(ps[5]._p);last._p.addnext(clone);last=Paragraph(clone,ps[5]._parent);fill(last,value)
fill(ps[13],'                            2026年10月29日 ')
for i in [0,1,2,4,6,7,8,9,10,11,12]:assert ps[i]._p.xml==original.paragraphs[i]._p.xml,i
assert d.sections[0]._sectPr.xml==original.sections[0]._sectPr.xml
name='粟瑞峰DeepSeek、AutoDL及ChatGPT报销情况说明书.docx'
d.save(w/name)
(w/'artifact.md').write_text(json.dumps({'reference':str(template),'sha256':hashlib.sha256(template.read_bytes()).hexdigest(),'format':'preserve official template title with underline, original fonts, spacing, margins and signature labels','filled_slots':['group/advisor/expense','three service purposes and actual amounts','date'],'amounts':{'DeepSeek':373.63,'AutoDL':258.69,'ChatGPT':136.25,'total':768.57},'AutoDL_source':'original invoice #26322000008820099886','ChatGPT_source':'original reimbursement directory, invoice not verified'},ensure_ascii=False,indent=2),encoding='utf-8')
print(w/name)
