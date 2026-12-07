from pathlib import Path
from copy import deepcopy
import json,shutil
from decimal import Decimal
from docx import Document
from docx.shared import Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH

root=Path(__file__).resolve().parent
source=Path('C:/Users/54177/Desktop/大创报销付款详情-20261026/TaoToken两个账号支付截图.docx')
shutil.copy2(source,root/'更新前备份.docx')
d=Document(source)
old=root.parent/'payment-screenshots-20261025';ns={}
exec((old/'build_docs.py').read_text(encoding='utf-8').split("ds=prepare(ds_specs,'DS')")[0].replace('ROOT=Path(__file__).resolve().parent',f'ROOT=Path({str(old)!r})'),ns)
pages=json.loads((root.parent/'taotoken-first-invoice-20261028/账号8991-全部订单.json').read_text(encoding='utf-8'))
allrows=[r for page in pages for r in page if len(r)>7 and r[6] in ('微信','钱包')]
wechat=sorted([r for r in allrows if r[6]=='微信'],key=lambda r:r[1])
wallet=[r for r in allrows if r[6]=='钱包']
total=lambda rows,k:sum((Decimal(r[k].replace(',','')) for r in rows),Decimal(0))
assert len(wechat)==13 and len(wallet)==15
assert total(wechat,5)==2441 and total(wechat,4)==1500 and total(wallet,5)==1485
direct=total([r for r in wechat if r[3].startswith('Plan')],5)
assert direct==941
package=direct+total(wallet,5)
assert package==2426 and Decimal(2441)-package==15
summary=dict(account='8991',verified_date='2026-10-28',overview_credits_used=244059,overview_credits_total=244000,progress='100.00%',wallet_balance='15.00',range_start='2026-09-29',range_end='2026-10-28',calls=131389,tokens=6672340383,billing_credits='244428.7021',wechat_paid='2441.00',purchased_package_cost='2426.00',invoice_status='开票中',invoice_application='INV20261028002152444878034')
(root/'账号8991-核对汇总.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'账号8991-13笔微信订单.json').write_text(json.dumps(wechat,ensure_ascii=False,indent=2),encoding='utf-8')

for p in d.paragraphs:
    if p.text.startswith('两个账号合计3,085.00元均已申请开票'):
        p.text='两个账号合计3,085.00元均已申请开票：用户8601的6笔订单644.00元，账号8991的13笔订单2,441.00元。以下为用户8601回执，8991回执附于后文；8991最新核验仍为开票中。正式发票出具后替换相应回执。'
    if p.text.startswith('后续待补：两个账号的正式发票文件'):
        p.text='8991套餐耗尽证明已补齐。后续待补：两个账号的正式发票文件；8991钱包尚余15元，这部分余额尚无实际消耗证明，已单列。'

# Update the former 8991 usage page in place, preserving every payment screenshot.
body=d._element.body;elements=list(body)
start=next(i for i,e in enumerate(elements) if 'TaoToken 套餐用量凭证' in ''.join(e.itertext()))
end=next(i for i,e in enumerate(elements) if '用户8601订单与付款核对' in ''.join(e.itertext()))
if elements[end-1].xpath('.//w:br[@w:type="page"]'):end-=1
anchor=elements[end]
for e in elements[start:end]:body.remove(e)
new=[]
def addp(text,style=None):
    p=d.add_paragraph(text,style);new.append(p._p);return p
addp('账号8991套餐耗尽证明','Title')
addp('2026年10月28日核验，官方总览显示Pro套餐额度已用100.00%，已用244,059 / 244,000 Credits，当前周期至2026-11-11。钱包余额仍为15元。')
t=ns['table'](d,['用量统计期间','累计调用次数','累计 Tokens','累计 Credits'],[('2026-09-29 至 2026-10-28','131,389','6,672,340,383','244,428.7021')],[6.1,3,4.6,3.9]);new.append(t._tbl)
addp('累计数值取自官方用量统计。总览与用量统计显示的Credits数值存在差异，均按各页面原值保留；人民币费用总计栏为空。')
p=addp('');p.alignment=WD_ALIGN_PARAGRAPH.CENTER
p.add_run().add_picture(str(root/'账号8991-套餐耗尽.jpg'),width=Cm(14.0))
addp('该截图证明所购套餐额度已耗尽。2,441元发票申请仍为开票中；钱包剩余15元与套餐额度分别核对。订单资金对应表另附。')
for e in new:anchor.addprevious(e)

d.add_page_break();d.add_paragraph('账号8991订单与资金核对',style='Title')
d.add_paragraph('已核对13笔成功微信付款，共2,441.00元，与支付详情图01、02、09至19逐笔对应。钱包内部购买补充包的15笔扣款未重复计为微信实付或重复开票。')
images=[1,2]+list(range(9,20))
ns['table'](d,['支付图','平台订单号','金额 元','商品'],[(f'{i:02d}',r[2],r[5],r[3]) for i,r in zip(images,wechat)],[1.6,8.0,2.6,5.4])
d.add_heading('资金与套餐对应',1)
ns['table'](d,['核对项目','金额 元'],[
    ('13笔微信外部实付','2,441.00'),
    ('其中4笔充值进入钱包','1,500.00'),
    ('其中9笔微信直接购买套餐','941.00'),
    ('钱包内15笔补充包扣款','1,485.00'),
    ('已购套餐对应金额 941.00 + 1485.00','2,426.00'),
    ('钱包余额 1500.00 - 1485.00','15.00')],[13.4,4.2])
d.add_paragraph('套餐订单金额2,426.00元可由原始订单直接核对；套餐用量页已显示耗尽。其余15元仍为钱包余额。平台尚未提供实际消耗人民币金额证明，未以Credits比例乘以充值金额推算消耗。')
d.save(root/'TaoToken两个账号支付截图.docx')
assert len(d.tables[0].rows)==20
assert sum(1 for p in d.paragraphs if p.text=='账号8991套餐耗尽证明')==1
print('Updated 8991 exhaustion evidence, cumulative usage, 13 orders and 15 CNY remaining wallet reconciliation.')
