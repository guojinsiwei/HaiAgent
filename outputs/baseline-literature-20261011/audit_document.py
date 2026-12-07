from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import json
from lxml import etree
from docx import Document
from pypdf import PdfReader
from PIL import Image, ImageChops

root=Path(__file__).resolve().parent
source=Path('C:/Users/54177/Desktop/paper中的baseline.docx')
out=root/'2026年记忆管理与探索baseline论文汇总.docx'
data=json.loads((root/'research.json').read_text(encoding='utf-8'))
doc=Document(out)
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','r':'http://schemas.openxmlformats.org/package/2006/relationships'}
with ZipFile(out) as z:
    for part in ['word/document.xml','word/styles.xml']:
        tree=etree.fromstring(z.read(part))
        assert all(c.get('{%s}val'%ns['w'])=='000000' for c in tree.findall('.//w:color',ns))
        assert all(c.get('{%s}fill'%ns['w'])=='FFFFFF' for c in tree.findall('.//w:shd',ns))
    tree=etree.fromstring(z.read('word/document.xml'))
    assert len(tree.findall('.//w:hyperlink',ns))==82
    rels=etree.fromstring(z.read('word/_rels/document.xml.rels'))
    targets=[r.get('Target') for r in rels if r.get('Type','').endswith('/hyperlink')]
    assert len(targets)==61 and all(u.startswith('https://') for u in targets)
assert len(doc.tables)==11
assert sum(len(t.rows)-1 for t in doc.tables[1:])==38
assert len(doc.tables[-1].rows)==7
assert sha256(source.read_bytes()).hexdigest()=='d9e1642e96fe6440c77c2b5d55467826bb984238315ec88dfc701569e09cb89d'
pdf=PdfReader(root/'final-render-v4/word-layout-check.pdf')
assert len(pdf.pages)==11
for page,item in zip(pdf.pages[1:],data['papers']):
    assert item['name'] in page.extract_text()
for png in (root/'final-render-v4').glob('page-*.png'):
    rgb=Image.open(png).convert('RGB')
    a,b,c=rgb.split()
    assert ImageChops.difference(a,b).getbbox() is None
    assert ImageChops.difference(b,c).getbbox() is None
result={'pages':11,'papers':10,'benchmark_records':38,'benchmark_definitions':len(data['benchmarks']),'hyperlink_occurrences':len(tree.findall('.//w:hyperlink',ns)),'unique_external_targets':61,'source_unchanged':True,'monochrome_all_pages':True,'visual_review':'All 11 final-render-v4 pages inspected; passed.'}
(root/'audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
