from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from lxml import etree as E
from PIL import Image, ImageChops
from pypdf import PdfReader
import json

root = Path(__file__).resolve().parent
src = Path('C:/Users/54177/Desktop/baseline.docx')
dst = root / 'baseline_六个Benchmark详细介绍.docx'
ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
assert sha256(src.read_bytes()).hexdigest() == 'cecdb16f30af2841b58e0c9fbd49aac7ebc9f1c3fba7fd9ea8bbdb090d3cad6e'
with ZipFile(src) as a, ZipFile(dst) as b:
    x, y = [E.fromstring(z.read('word/document.xml')) for z in (a, b)]
    xb, yb = [v.find('w:body', ns) for v in (x, y)]
    old = [n for n in xb if n.tag != '{'+ns['w']+'}sectPr']
    assert all(E.tostring(n) == E.tostring(yb[i]) for i, n in enumerate(old))
    for name in a.namelist():
        if name not in ('word/document.xml', 'word/_rels/document.xml.rels'):
            assert a.read(name) == b.read(name)
    assert len(y.findall('.//w:tbl', ns)) == 10
    added = list(yb)[len(old):-1]
    assert len([h for n in added for h in n.findall('.//w:hyperlink', ns)]) == 18
    for n in added:
        for c in n.findall('.//w:color', ns):
            assert c.get('{'+ns['w']+'}val') == '000000'
pdf = PdfReader(root / 'final-render-v1/word-layout-check.pdf').pages
assert len(pdf) == 11
for i, name in enumerate(['AppWorld', 'ALFWorld', 'LoCoMo', 'LongMemEval', 'WebArena', 'HotpotQA'], 5):
    assert name in pdf[i].extract_text()
for path in sorted((root / 'final-render-v1').glob('page-*.png')):
    r, g, b = Image.open(path).convert('RGB').split()
    assert ImageChops.difference(r, g).getbbox() is None
    assert ImageChops.difference(g, b).getbbox() is None
print(json.dumps({'pages': len(pdf), 'benchmarks_added': 6, 'added_links': 18, 'original_content_preserved': True, 'all_pages_grayscale': True, 'output_sha256': sha256(dst.read_bytes()).hexdigest()}, ensure_ascii=False))
