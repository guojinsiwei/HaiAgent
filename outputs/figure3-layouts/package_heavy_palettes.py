from pathlib import Path
import json
from zipfile import ZipFile, ZIP_DEFLATED

study = Path(__file__).resolve().parent / 'heavy-palette-study'
members = ['contact.png', 'index.html']
for number in range(1,7):
    version = 'P' + str(number)
    directory = study / version
    validation = json.loads((directory / 'verification.json').read_text(encoding='utf8'))
    assert validation['outside'] == validation['text_text_intersections'] == []
    assert validation['editable_text'] == 58 and validation['native_cells'] == 242
    assert validation['svg_fonts_rendered'] == validation['native_fonts_rendered'] == ['Arial-Black']
    for name in ('Figure3.drawio', 'Figure3.svg', 'Figure3.pdf', 'preview.png', 'style.json'):
        members.append(version + '/' + name)

package = study / '图三-特粗版六种配色.zip'
with ZipFile(package,'w',ZIP_DEFLATED) as archive:
    for member in members:
        archive.write(study / member, member)
with ZipFile(package) as archive:
    assert archive.testzip() is None
    print(f'{len(members)} files, {package.stat().st_size:,} bytes')
