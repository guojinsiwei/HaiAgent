from pathlib import Path
from shutil import copy2
from copy import deepcopy
from io import BytesIO
import json,hashlib
from PIL import Image
from docx import Document
from docx.shared import Cm,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parent
DESK=Path(r'C:\Users\54177\Desktop\大创报销付款详情-20261026')
source=DESK/'TaoToken两个账号支付截图.docx'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
source_hash=sha(source)
copy2(source,ROOT/'补充8991前备份-TaoToken两个账号支付截图.docx')
im=Image.open(ROOT/'8991-套餐耗尽及余额原始.jpg')
im.crop((0,0,1493,550)).save(ROOT/'8991-套餐耗尽及余额-文档.png')
doc=Document(source)
assert len(doc.inline_shapes)==35 and not doc.tables and not any(p.text for p in doc.paragraphs)
original=[hashlib.sha256(doc.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob).hexdigest() for s in doc.inline_shapes]
for index,name in [(21,'8991-套餐耗尽及余额-文档.png'),(22,'8991-累计用量-文档.png')]:
    shape=doc.inline_shapes[index]
    part=doc.part.related_parts[shape._inline.graphic.graphicData.pic.blipFill.blip.embed]
    part._blob=(ROOT/name).read_bytes()
    im=Image.open(ROOT/name)
    width=int(Cm(27)); shape.width=width
    height=round(width*im.height/im.width)
    shape.height=height
    shape._inline.graphic.graphicData.pic.spPr.xfrm.ext.cy=height
# Give the two wide 8991 screenshots landscape pages so their text remains readable.
def image_paragraph(index):
    node=doc.inline_shapes[index]._inline
    while node.tag!=qn('w:p'):node=node.getparent()
    return node
base_section=deepcopy(doc.sections[0]._sectPr)
def close_section(p,landscape=False):
    section=deepcopy(base_section)
    start=section.find(qn('w:type'))
    if start is None:start=OxmlElement('w:type');section.insert(0,start)
    start.set(qn('w:val'),'nextPage')
    if landscape:
        size=section.find(qn('w:pgSz'))
        size.set(qn('w:w'),str(Cm(29.7).twips));size.set(qn('w:h'),str(Cm(21).twips));size.set(qn('w:orient'),'landscape')
    p.get_or_add_pPr().append(section)
close_section(image_paragraph(20))
close_section(image_paragraph(22),True)
for index in (21,23):
    ppr=image_paragraph(index).get_or_add_pPr()
    br=ppr.find(qn('w:pageBreakBefore'))
    if br is not None:ppr.remove(br)
# Add a real page of model calls as supporting detail in the existing landscape section.
p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.page_break_before=True
p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
p.paragraph_format.line_spacing=1
r=p.add_run();r.font.size=Pt(1)
r.add_picture(str(ROOT/'8991-调用明细.png'),width=Cm(27))
out=ROOT/source.name;doc.save(out)
checked=Document(out)
assert len(checked.inline_shapes)==36 and not checked.tables and not any(p.text for p in checked.paragraphs)
for i,s in enumerate(list(checked.inline_shapes)[:35]):
    digest=hashlib.sha256(checked.part.related_parts[s._inline.graphic.graphicData.pic.blipFill.blip.embed].blob).hexdigest()
    assert (digest!=original[i]) if i in (21,22) else (digest==original[i]),i
summary={
    'account':'18992248991','verified_date':'2026-10-28',
    'wallet_balance':15,'wallet_monthly_consumption':0,
    'plan_credits_used':244059,'plan_credits_purchased':244000,'plan_usage':'100.00%',
    'range_start':'2026-09-29','range_end':'2026-10-28',
    'calls':131389,'tokens':6672340383,'billing_credits':'244428.7021',
    'billing_currency_total_shown':'—',
    'wechat_payment_count':13,'wechat_payment_total':2441,
    'purchased_plan_cost_from_orders':2426,
    'unconsumed_wallet_amount_excluded':15,
    'full_invoice_amount_consumption_proven':False,
    'official_detail_export_file_received':False,
    'source_document_sha256':source_hash,
    'new_document_sha256':sha(out),
    'preserved_existing_images':33,'replaced_images':[21,22],'added_images':1
}
(ROOT/'8991-本次核对汇总.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
notes='''TaoToken账号8991补充材料核对说明
核对日期：2026年10月28日

账号：18992248991
套餐：Pro；当前周期至2026年11月11日。
套餐用量：244,059 / 244,000 Credits，页面显示100.00%，套餐已耗尽。
累计用量区间：2026年9月29日至10月28日。
调用次数：131,389；Token总量：6,672,340,383；Credits消耗：244428.7021。
用量统计页的“费用总计”显示“—”，未展示人民币消耗金额。调用明细中的“套餐抵扣”“免费额度”按原页面保留。

根据现有订单核对：13笔微信支付共2441元，其中已购套餐成本2426元，钱包余额15元。本次账号已消耗套餐金额按2426元核对，15元余额不计为已消耗费用。
钱包页面仍显示余额15元、本月已用0元，不能据此声称2441元已全部消耗；要按2441元全额申报，仍需补15元实际消耗证明，或从本次申报金额中扣除15元。

本轮补充：替换Word内8991套餐耗尽及累计用量两张截图，完整显示统计数字；追加一页真实模型调用明细样例。原发票、19笔支付详情、8601证明和平台订单截图均保留。
官方明细导出按钮本轮未返回下载文件，因此没有将页面摘录冒充官方全量导出账单。原始页面截图及核对记录同时保存。
'''
(ROOT/'8991-金额与消耗核对说明.txt').write_text(notes,encoding='utf-8-sig')
print('已更新36张图片：替换2张8991证明，新增1张真实调用明细，其余33张不变。')
