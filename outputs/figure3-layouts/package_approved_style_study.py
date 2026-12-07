from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import json
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parent
study = root / 'approved-style-study'
original = root / 'variants' / '26-reference-case-story'
svg_ns = {'s': 'http://www.w3.org/2000/svg'}

def compare_to_original(folder):
    src = ET.parse(original / 'Figure3.drawio')
    new = ET.parse(folder / 'Figure3.drawio')
    original_cells = src.findall('.//mxCell')
    variant_cells = new.findall('.//mxCell')
    assert len(original_cells) == len(variant_cells)
    for before, after in zip(original_cells, variant_cells):
        for attr in ('id', 'value', 'parent', 'source', 'target'):
            assert before.get(attr) == after.get(attr)
        if before.get('value') == 'Inline edit':
            geo = before.find('mxGeometry')
            geo.set('x', str(float(geo.get('x')) - 40))
        assert [ET.tostring(child) for child in before] == [ET.tostring(child) for child in after]
        if 'image=data:' in before.get('style', ''):
            assert before.get('style') == after.get('style')
    src_svg = ET.parse(original / 'Figure3.svg')
    new_svg = ET.parse(folder / 'Figure3.svg')
    assert src_svg.find('.//s:image',svg_ns).get('href') == new_svg.find('.//s:image',svg_ns).get('href')

ids = [letter + number for letter in 'ABCD' for number in '12']
for slug in ids:
    compare_to_original(study / slug)
    assert not json.loads((study / slug / 'verification.json').read_text(encoding='utf-8'))['outside']

archive = root / '图三-定稿版式-四种配色两套字体.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as package:
    for name in ('index.html','contact.png'):
        package.write(study / name, name)
    for slug in ids:
        for name in ('Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png','style.json'):
            package.write(study / slug / name, slug + '/' + name)
with ZipFile(archive) as package:
    assert package.testzip() is None
    print(len(package.namelist()), 'files,', archive.stat().st_size, 'bytes')
