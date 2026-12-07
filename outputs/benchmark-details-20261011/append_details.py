from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from hashlib import sha256
from copy import deepcopy
import json
from lxml import etree as E

ROOT=Path(__file__).resolve().parent
SOURCE=Path('C:/Users/54177/Desktop/baseline.docx')
OUT=ROOT/'baseline_六个Benchmark详细介绍.docx'
EXPECTED='cecdb16f30af2841b58e0c9fbd49aac7ebc9f1c3fba7fd9ea8bbdb090d3cad6e'
assert sha256(SOURCE.read_bytes()).hexdigest()==EXPECTED
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/package/2006/relationships'
def w(n): return '{'+W+'}'+n
def elem(n,**atts):
    x=E.Element(w(n))
    for k,v in atts.items(): x.set(w(k),str(v))
    return x
with ZipFile(SOURCE) as z:
    blobs={n:z.read(n) for n in z.namelist()}
document=E.fromstring(blobs['word/document.xml'])
rels=E.fromstring(blobs['word/_rels/document.xml.rels'])
body=document.find(w('body'))
original_nodes=[E.tostring(n) for n in body if n.tag!=w('sectPr')]
sect=body.find(w('sectPr'))
added=[]

def run(text,bold=False,size=22,latin='Times New Roman',east='宋体',underline=False):
    r=elem('r'); pr=elem('rPr')
    pr.append(elem('rFonts',ascii=latin,hAnsi=latin,eastAsia=east,cs=latin))
    pr.append(elem('color',val='000000')); pr.append(elem('sz',val=size)); pr.append(elem('szCs',val=size))
    if bold: pr.append(elem('b'))
    if underline: pr.append(elem('u',val='single'))
    r.append(pr); t=elem('t'); t.set('{http://www.w3.org/XML/1998/namespace}space','preserve'); t.text=text; r.append(t)
    return r

def para(text='',bold=False,size=22,page=False,keep=False):
    p=elem('p'); pr=elem('pPr'); pr.append(elem('pStyle',val='Normal'))
    pr.append(elem('spacing',before='0',after='120',line='288',lineRule='auto'))
    pr.append(elem('snapToGrid',val='0')); pr.append(elem('widowControl'))
    pr.append(elem('ind',firstLine='0',left='0',right='0'))
    if page: pr.append(elem('pageBreakBefore'))
    if keep: pr.append(elem('keepNext'))
    p.append(pr)
    if text: p.append(run(text,bold,size,'Arial' if size>22 else 'Times New Roman','黑体' if size>22 else '宋体'))
    body.insert(body.index(sect),p); added.append(p)
    return p

def hyperlink(p,label,url):
    ids={x.get('Id') for x in rels}
    i=1
    while 'rIdBench'+str(i) in ids: i+=1
    rid='rIdBench'+str(i)
    x=E.SubElement(rels,'{'+P+'}Relationship',Id=rid,Type=R+'/hyperlink',Target=url,TargetMode='External')
    h=elem('hyperlink'); h.set('{'+R+'}id',rid); h.append(run(label,underline=True)); p.append(h)

data=json.loads((ROOT/'details.json').read_text(encoding='utf-8'))
para('常见 Benchmark 详细介绍',True,30,page=True,keep=True)
for i,item in enumerate(data):
    para(item['name'],True,28,page=i>0,keep=True)
    for label,text in item['paragraphs']:
        p=para(); p.append(run(label+'  ',bold=True)); p.append(run(text))
    p=para(); p.append(run('链接  ',bold=True))
    for j,(label,url) in enumerate(item['links']):
        if j: p.append(run('  /  '))
        hyperlink(p,label,url)

assert [E.tostring(n) for n in list(body)[:len(original_nodes)]]==original_nodes
blobs['word/document.xml']=E.tostring(document,xml_declaration=True,encoding='UTF-8',standalone=True)
blobs['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
    for name,blob in blobs.items(): z.writestr(name,blob)
with ZipFile(SOURCE) as src,ZipFile(OUT) as dst:
    for n in src.namelist():
        if n not in ['word/document.xml','word/_rels/document.xml.rels']:
            assert src.read(n)==dst.read(n)
assert sha256(SOURCE.read_bytes()).hexdigest()==EXPECTED
print(OUT)
print('Appended 6 benchmark descriptions; original body and other package parts preserved.')
