from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from copy import deepcopy
from hashlib import sha256
from lxml import etree as E
import json

ROOT=Path(__file__).resolve().parent
SOURCE=Path('C:/Users/54177/Desktop/baseline.docx')
OUT=ROOT/'baseline.docx'
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/package/2006/relationships'
def w(n): return '{'+W+'}'+n
def el(n,**a):
 x=E.Element(w(n))
 for k,v in a.items(): x.set(w(k),str(v))
 return x
original=SOURCE.read_bytes()
(ROOT/'baseline.before.docx').write_bytes(original)
with ZipFile(SOURCE) as z: blobs={n:z.read(n) for n in z.namelist()}
doc=E.fromstring(blobs['word/document.xml'])
rels=E.fromstring(blobs['word/_rels/document.xml.rels'])
body=doc.find(w('body'))
original_nodes=list(body)
original_xml=[E.tostring(n) for n in original_nodes]
anchor=next(p for p in body if ''.join(t.text or '' for t in p.iter(w('t')))=='常见 Benchmark 详细介绍')
template=body.find(w('tbl'))
added=[]
def run(text,bold=False,size=22,font='Times New Roman',under=False):
 r=el('r'); pr=el('rPr'); pr.append(el('rFonts',ascii=font,hAnsi=font,eastAsia='宋体'))
 pr.append(el('sz',val=size)); pr.append(el('color',val='000000'))
 if bold: pr.append(el('b'))
 if under: pr.append(el('u',val='single'))
 r.append(pr); t=el('t'); t.set('{http://www.w3.org/XML/1998/namespace}space','preserve'); t.text=text; r.append(t)
 return r
def link(p,label,url,size=22):
 rid='rIdAdded'+str(len(rels)+1)
 E.SubElement(rels,'{'+P+'}Relationship',Id=rid,Type=R+'/hyperlink',Target=url,TargetMode='External')
 h=el('hyperlink'); h.set('{'+R+'}id',rid); h.append(run(label,size=size,under=True)); p.append(h)
def para(text='',page=False,keep=False,size=22):
 p=el('p'); pr=el('pPr'); pr.append(el('pStyle',val='Normal'))
 pr.append(el('spacing',after=120,line=288,lineRule='auto')); pr.append(el('snapToGrid',val=0))
 pr.append(el('widowControl')); pr.append(el('ind',left=0,right=0,firstLine=0))
 if page: pr.append(el('pageBreakBefore'))
 if keep: pr.append(el('keepNext'))
 p.append(pr)
 if text: p.append(run(text,size=size))
 return p
def insert(n): body.insert(body.index(anchor),n); added.append(n)
def table(rows):
 t=deepcopy(template)
 for tr in list(t.findall(w('tr'))): t.remove(tr)
 header=deepcopy(template.find(w('tr'))); t.append(header)
 row_template=template.findall(w('tr'))[1]
 for i,(name,desc,label,url) in enumerate(rows):
  tr=deepcopy(row_template)
  for j,cell in enumerate(tr.findall(w('tc'))):
   for child in list(cell):
    if child.tag!=w('tcPr'): cell.remove(child)
   p=para(size=21)
   pr=p.find(w('pPr')); pr.find(w('spacing')).set(w('after'),'0')
   pr.append(el('jc',val='center' if j==2 else 'left'))
   if j==2: link(p,label,url,21)
   else: p.append(run(name if j==0 else desc,bold=j==0,size=21))
   cell.append(p)
  t.append(tr)
 # Prevent duplicated Word paragraph identifiers in copied rows.
 for n in t.iter():
  for key in list(n.attrib):
   if key.endswith('}paraId') or key.endswith('}textId'): del n.attrib[key]
 return t

papers=[
 {'name':'RE-TRAC','paper':'https://proceedings.mlr.press/v306/zhu26bd.html',
  'summary':'  发表于 ICML 2026.7；递归压缩每轮搜索轨迹，保留证据、未解决问题、失败原因与后续计划，指导下一轮探索；包含免训练推理框架及小模型监督微调版本。',
  'rows':[
   ('BrowseComp','高难度网络检索与推理，需要多轮搜索、浏览及交叉核实才能找到明确答案；主结果使用完整的 1,266 题。','项目官网','https://openai.com/index/browsecomp/'),
   ('BrowseComp-ZH','面向中文互联网的高难度浏览与推理基准，含 289 道复杂多跳问题，考察线索检索、信息整合与答案验证。','官方数据','https://github.com/PALIN2018/BrowseComp-ZH'),
   ('GAIA','通用 AI 助手任务，需要结合推理、网络搜索和工具调用得到明确答案；原基准部分题目包含文件或多模态附件。','官方数据','https://huggingface.co/datasets/gaia-benchmark/GAIA'),
   ('XBench','深度搜索任务，要求通过多步检索和多来源信息整合回答复杂问题；论文结果表简称 XBench。','官方代码','https://github.com/xbench-ai/xbench-evals'),
   ('Humanity’s Last Exam（HLE）','跨数学、科学、人文等领域的高难度专家问答；论文在深度搜索 agent 设置下评测知识获取与复杂推理。','项目官网','https://lastexam.ai/')],
  'note':'补充：BrowseComp300 是从 BrowseComp 随机抽取的 300 题子集，用于测试时扩展比较及部分消融，不另算一个独立基准。',
  'evidence':'https://arxiv.org/html/2602.02486#S5'},
 {'name':'SGE（Expanding LLM Agent Boundaries）','paper':'https://arxiv.org/abs/2603.02045',
  'summary':'  列入 NeurIPS 2026 官方 Poster 清单（截至 2026-10-15 已录用）；通过高温策略采样、低温动作生成和成功／失败策略反思，改善强化学习中的探索。',
  'rows':[
   ('Coding（Hard）','将 LeetCodeDataset 的 Python 编程题改为多轮代码生成与修正环境，根据执行反馈继续尝试，通过单元测试判定成功；使用 Hard 子集，训练 606 题、测试 228 题。','论文设置','https://arxiv.org/html/2603.02045#A3.SS1'),
   ('AndroidWorld','手机 UI 操作环境，读取屏幕图像并执行点击、滑动和输入；使用 26 个训练任务、30 个测试任务，测试含训练未见应用。','原始论文','https://arxiv.org/abs/2405.14573'),
   ('Language Rearrangement（LangR）','在家庭仿真环境按语言指令移动和摆放物品；使用局部文字观察及导航、抓取等高层动作，在未见房屋 New Scenes 的 100 个测试回合上评估。','原始论文','https://arxiv.org/abs/2310.17722'),
   ('AppWorld','通过 Python 和应用 API 完成多步骤任务；SGE 仅使用 Easy 类别，训练 36 题、测试 57 道 Test Normal 题，不是完整 AppWorld 测试集。','项目官网','https://appworld.dev/')],
  'note':'范围说明：主实验为上述四类环境，比较 RL 训练后的策略及其在未见任务上的泛化。Coding 是 LeetCodeDataset 的多轮适配，不是 SWE-bench；LangR 也不是 ALFWorld。',
  'evidence':'https://arxiv.org/html/2603.02045#S4.SS1'}]
for item in papers:
 p=para(page=True,keep=True); p.append(run(item['name']+'  ',bold=True,size=28,font='Arial')); link(p,'论文',item['paper']); p.append(run(item['summary'])); insert(p)
 insert(para('所测的Benchmark：',keep=True))
 insert(table(item['rows']))
 note=para(item['note'],size=21); note.find(w('pPr')).find(w('spacing')).set(w('before'),'120'); insert(note)
 p=para(size=21); p.append(run('核对来源：',size=21)); link(p,'论文实验设置',item['evidence'],21)
 if item['name'].startswith('SGE'):
  p.append(run('  /  ',size=21)); link(p,'NeurIPS 2026 官方清单','https://neurips.cc/Downloads/2026',21)
 insert(p)
 insert(para())

assert [E.tostring(n) for n in body if n not in added]==original_xml
blobs['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
blobs['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
 for name,data in blobs.items(): z.writestr(name,data)
with ZipFile(SOURCE) as a,ZipFile(OUT) as b:
 for name in a.namelist():
  if name not in ['word/document.xml','word/_rels/document.xml.rels']: assert a.read(name)==b.read(name)
assert SOURCE.read_bytes()==original
(ROOT/'audit.json').write_text(json.dumps({'source_sha256':sha256(original).hexdigest(),'output_sha256':sha256(OUT.read_bytes()).hexdigest(),'original_nodes_preserved':len(original_nodes),'papers_added':2,'benchmark_rows_added':9},indent=2),encoding='utf-8')
print(OUT)
