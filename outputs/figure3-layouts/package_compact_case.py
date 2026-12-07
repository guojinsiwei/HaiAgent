"""Collect the editable figure, paper exports, generator and archived case evidence."""
import json
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parent
drawing = root / 'variants/27-compact-case'
archive = root / '图三-紧凑双列-可编辑.zip'
audit = json.loads((drawing/'verification.json').read_text(encoding='utf8'))
assert not audit['outside']
assert not json.loads((drawing/'text-fit.json').read_text(encoding='utf8'))
assert audit['image_cells'] == 1
assert audit['editable_text'] > 30
ET.parse(drawing / 'Figure3.drawio')
assert (drawing / 'Figure3.pdf').read_bytes().startswith(b'%PDF')

caption = ('WebArena Verified task 244 illustrates how an agent resolves an ambiguous review author. '
           'The left column summarizes the recorded semantic routes across three stages. '
           'The right column shows the two candidate identities, the unchanged candidate set '
           'after repeated name-cell clicks, and the use of retained review evidence to select '
           'the review detail route. The F18 author field supplies the email. The official score is 1.\n')
(drawing / 'caption.txt').write_text(caption, encoding='utf8')

with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
    for name in ['Figure3.drawio','Figure3.svg','Figure3.pdf','preview.png','caption.txt']:
        bundle.write(drawing/name, name)
    for name in ['evidence.json','official-eval.json']:
        bundle.write(drawing/name, 'evidence/'+name)
    for name in ['build_compact_case.py','build_real_case.py','common.py','engine_base.py']:
        bundle.write(root/name,'source/'+name)
    inputs = root / '真实案例图三-交付包/source/case-source'
    for path in sorted(inputs.rglob('*')):
        if path.is_file():
            bundle.write(path, 'source/case-source/'+path.relative_to(inputs).as_posix())
with zipfile.ZipFile(archive) as bundle:
    assert bundle.testzip() is None
    print('Verified bundle', len(bundle.namelist()), 'files')
