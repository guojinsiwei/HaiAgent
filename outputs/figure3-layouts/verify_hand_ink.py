"""Verify the figure's editable labels, actual fonts and PDF at publication size."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image
from pypdf import PdfReader
import pypdfium2


folder = Path(__file__).resolve().parent / 'P1-hand-ink'
verification = folder / 'verification.json'
check = json.loads(verification.read_text(encoding='utf8'))
svg = ET.parse(folder / 'Figure3.svg')
drawio = ET.parse(folder / 'Figure3.drawio')
reference = ET.parse(folder.parent / 'P1-refined' / 'Figure3.svg')
text_tag = '{http://www.w3.org/2000/svg}text'
image_tag = '{http://www.w3.org/2000/svg}image'

def labels(tree):
    return [' '.join(''.join(node.itertext()).split()) for node in tree.iter(text_tag)]

assert labels(svg) == labels(reference)
assert next(svg.iter(image_tag)).get('href') == next(reference.iter(image_tag)).get('href')
assert check['native_cells'] == len(drawio.findall('.//mxCell'))
assert check['editable_text'] == len(labels(svg))
for name in ('preview.png', 'native-preview.png'):
    with Image.open(folder / name) as view:
        assert view.size == (check['width'], check['height'])

pdf_path = folder / 'Figure3.pdf'
pdf = PdfReader(pdf_path)
assert len(pdf.pages) == 1
page = pdf.pages[0]
assert abs(float(page.mediabox.width) - 7.2 * 72) < 1
embedded_fonts = []
for ref in page['/Resources']['/Font'].values():
    font = ref.get_object()
    for desc in font.get('/DescendantFonts', [ref]):
        physical_font = desc.get_object()
        descriptor = physical_font['/FontDescriptor']
        embedded = any(key in descriptor for key in ('/FontFile', '/FontFile2', '/FontFile3'))
        embedded_fonts.append([str(physical_font['/BaseFont']), embedded])
assert embedded_fonts and all(embedded for _, embedded in embedded_fonts)
pdf_font_names = {name.split('+')[-1].lstrip('/') for name, _ in embedded_fonts}
check['pdf_fonts_embedded'] = embedded_fonts
check['pdf_pages'] = len(pdf.pages)
check['pdf_width_inches'] = round(float(page.mediabox.width) / 72, 2)
check['publisher_preview_dpi'] = 96
check['case_labels_match_reference'] = True
check['original_screenshot_unchanged'] = True
verification.write_text(json.dumps(check, ensure_ascii=False, indent=2), encoding='utf8')
doc = pypdfium2.PdfDocument(pdf_path)
bitmap = doc[0].render(scale=96/72)
bitmap.to_pil().save(folder / 'paper-width-check.png')
print('PDF:', sorted(pdf_font_names), 'SVG:', check['svg_fonts_rendered'], 'draw.io:', check['native_fonts_rendered'])
print('Out of bounds:', check['outside'], 'intersecting text:', check['text_text_intersections'])
