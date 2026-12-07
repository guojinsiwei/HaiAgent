from pathlib import Path
import json,csv,shutil,re
from docx import Document
from docx.shared import Cm,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

root=Path(__file__).resolve().parent
desktop=Path('C:/Users/54177/Desktop/大创报销付款详情-20261026')
source=desktop/'TaoToken两个账号支付截图.docx'
shutil.copy2(source,root/'更新前备份.docx')
d=Document(source)
ns={}
old=root.parent/'payment-screenshots-20261025'
exec((old/'build_docs.py').read_text(encoding='utf-8').split("ds=prepare(ds_specs,'DS')")[0].replace('ROOT=Path(__file__).resolve().parent',f'ROOT=Path({str(old)!r})'),ns)

raw=json.loads((root/'用户8601-完整订单.json').read_text(encoding='utf-8'))
orders=sorted(raw[1:],key=lambda r:r[1])
assert len(orders)==6 and sum(int(r[5]) for r in orders)==644
assert all(r[6]=='微信' and r[7]=='支付成功' for r in orders)
paytimes=['2026-10-15 21:00:58','2026-10-16 19:32:07','2026-10-17 17:28:46','2026-10-17 17:29:08','2026-10-17 17:29:22','2026-10-18 23:57:25']
mapping=[]
for i,(row,paytime) in enumerate(zip(orders,paytimes),3):
    mapping.append(dict(image=i,account='用户8601',order_time=row[1],payment_time=paytime,order_id=row[2],product=row[3],amount=int(row[5]),payment_method=row[6],invoice_status='开票中'))
(root/'用户8601-订单付款对应表.json').write_text(json.dumps(mapping,ensure_ascii=False,indent=2),encoding='utf-8')
with (root/'用户8601-订单付款对应表.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(['图片编号','账号','订单创建时间','微信支付时间','订单号','商品','实付金额 元','支付方式','开票状态'])
    for r in mapping:w.writerow([r[k] for k in ['image','account','order_time','payment_time','order_id','product','amount','payment_method','invoice_status']])

# Replace only the opening page. Retain the user's existing receipts, styles and layout.
body=d._element.body;elements=list(body)
index=next(i for i,e in enumerate(elements) if 'TaoToken 付款索引' in ''.join(e.itertext()))
if elements[index-1].xpath('.//w:br[@w:type="page"]'):index-=1
for e in elements[:index]:body.remove(e)
front=[]
def frontpara(text,style=None):
    p=d.add_paragraph(text,style);front.append(p._p);return p
frontpara('TaoToken 发票申请回执','Title')
frontpara('用户8601账号的套餐额度已耗尽，6 笔订单共 644.00 元已于 2026-10-28 00:07:28 提交合并开票，当前状态为开票中。正式发票出具后替换本页回执。')
frontpara('抬头：中山大学　税号：121000004558631445\n接收邮箱：5417779@qq.com　开票单号：INV20261028000728220246295')
p=frontpara('');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
p.add_run().add_picture(str(root/'用户8601-644元开票回执.jpg'),width=Cm(12.8))
frontpara('两账号付款已全部对应：账号8991共13笔、2,441.00元；用户8601共6笔、644.00元。合计19笔、3,085.00元，完整支付详情均已收录。')
frontpara('后续待补：用户8601的正式发票文件；账号8991额度耗尽或实际消耗人民币金额证明，以及满足条件后的发票。')
for e in reversed(front):body.insert(0,e)

for row in d.tables[0].rows[1:]:
    number=int(row.cells[0].text)
    row.cells[3].text='用户8601' if 3<=number<=8 else '账号8991'
    for p in row.cells[3].paragraphs:
        p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        for r in p.runs:r.font.size=Pt(9)
for p in d.paragraphs:
    if p.text.startswith('合计 19 笔，3,085.00 元。图片按实际支付时间排序'):
        p.text='合计19笔，3,085.00元；账号8991为2,441.00元，用户8601为644.00元。图片按微信实际支付时间排序，钱包内部扣款未重复计入。'
    if p.text.startswith('本截图能够说明该账号的套餐额度使用情况'):
        p.text='该截图记录账号8991在2026年10月23日的套餐额度使用情况，未提供已消耗人民币金额。该账号仍需取得实际消耗人民币金额证明，或在套餐耗尽后留存记录。用户8601账号的订单、额度耗尽证据和开票回执已另附。'

d.add_page_break();d.add_paragraph('用户8601订单与付款核对',style='Title')
d.add_paragraph('已查询该账号2020-01-01至2026-10-27的订单，平台共返回6笔成功微信付款，总额644.00元。149元为Plan Pro，其余5笔99元均为Plan补充包。它们与支付详情图03至08按日期、金额及相邻秒数逐笔对应。')
ns['table'](d,['图片','订单创建时间','订单号','金额 元'],[(f"{r['image']:02d}",r['order_time'],r['order_id'],f"{r['amount']:.2f}") for r in mapping],[1.4,5.4,8.2,2.6])
d.add_paragraph('对应微信支付时间：\n'+'\n'.join(f"图{r['image']:02d}　{r['payment_time']}　{r['amount']:.2f}元" for r in mapping))
d.add_paragraph('本账号订单已全部对应，原先待核对的5笔共495.00元已归入用户8601。')
d.add_heading('已提交合并开票',1)
d.add_paragraph('开票单号：INV20261028000728220246295\n申请时间：2026-10-28 00:07:28\n含税金额：644.00元　税额：36.43元　不含税金额：607.57元\n抬头：中山大学　税号：121000004558631445\n接收邮箱：5417779@qq.com　状态：开票中。平台尚未生成发票号码及正式发票文件。')

d.add_page_break();d.add_paragraph('用户8601套餐耗尽证明',style='Title')
d.add_paragraph('2026年10月27日核验，平台总览显示Pro套餐当前周期至2026-11-15，额度已用100.00%，已用64,005 / 64,000 Credits，钱包余额为0元。')
ns['table'](d,['用量统计期间','累计调用次数','累计 Tokens','累计 Credits'],[('2026-09-28 至 2026-10-27','25,550','999,477,261','64,005.2573')],[6.1,3,4.6,3.9])
d.add_paragraph('累计数值取自平台用量统计。人民币费用总计栏显示为空；该账号以套餐额度抵扣。以下总览截图用于证明已购套餐额度耗尽，6笔订单金额及开票回执与之对应。')
p=d.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
p.add_run().add_picture(str(root/'用户8601-套餐耗尽.jpg'),width=Cm(14.0))
d.add_paragraph('调用明细页面共25,550条，已留存页面文字证据；整批CSV导出未成功，现有下载文件只有表头，未作为有效消费明细附件。')

out=root/'TaoToken两个账号支付截图.docx';d.save(out)
assert all('账号待对应' not in cell.text for row in d.tables[0].rows for cell in row.cells)
assert len(d.tables[0].rows)==20
print(out)
