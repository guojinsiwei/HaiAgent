"""Validate rendered palette variants and record their embedded PDF font."""

import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from PIL import Image
from pypdf import PdfReader


study = Path(__file__).resolve().parent / 'heavy-palette-study'
folders = [Path(sys.argv[1])] if len(sys.argv) == 2 else [study / f'P{i}' for i in range(1, 7)]
for folder in folders:
    verification_file = folder / 'verification.json'
    check = json.loads(verification_file.read_text(encoding='utf8'))
    assert check['native_fonts_rendered'] == check['svg_fonts_rendered'] == ['Arial-Black']
    assert check['editable_text'] == 58
    assert check['native_cells'] == len(ET.parse(folder / 'Figure3.drawio').findall('.//mxCell'))
    assert not check['outside'] and not check['text_text_intersections']
    for filename in ('preview.png', 'native-preview.png'):
        with Image.open(folder / filename) as preview:
            assert preview.size == (1200, 1515)
    pdf = PdfReader(folder / 'Figure3.pdf')
    assert len(pdf.pages) == 1
    check['pdf_pages'] = len(pdf.pages)
    page = pdf.pages[0]
    assert abs(float(page.mediabox.width) - 7.2 * 72) < 1
    pdf_fonts = []
    for ref in page['/Resources']['/Font'].values():
        font = ref.get_object()
        physical_fonts = font.get('/DescendantFonts', [ref])
        for descendant in physical_fonts:
            physical = descendant.get_object()
            descriptor = physical['/FontDescriptor']
            embedded = any(key in descriptor for key in ('/FontFile', '/FontFile2', '/FontFile3'))
            pdf_fonts.append([str(physical['/BaseFont']), embedded])
    assert pdf_fonts and all('Arial-Black' in name and embedded for name, embedded in pdf_fonts)
    check['pdf_fonts_embedded'] = pdf_fonts
    verification_file.write_text(json.dumps(check, ensure_ascii=False, indent=2), encoding='utf8')
    print(f'{folder.name}: 58 labels, Arial Black embedded, single-page PDF, native and SVG previews verified')
