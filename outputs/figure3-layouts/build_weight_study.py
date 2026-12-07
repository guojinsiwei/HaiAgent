"""Generate two heavier, editable proofs of the accepted three-stage case figure."""
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'approved-style-study' / 'A1'
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
PROFILES = [
    ('bold', '加粗', 'Segoe UI Black', 'seguibl.ttf', 1.08, 1.4, 1.12),
    ('heavy', '特粗', 'Arial Black', 'ariblk.ttf', 1.14, 1.8, 1.24),
]

def set_style(style, key, value):
    pattern = rf'(^|;){key}=[^;]*(?=;|$)'
    if re.search(pattern, style):
        return re.sub(pattern, lambda match: match[1] + key + '=' + str(value), style)
    return style.rstrip(';') + ';' + key + '=' + str(value) + ';'

def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')

def make(slug, title, family, font_file, type_scale, line_scale, node_scale):
    dest = ROOT / 'weight-study' / slug
    dest.mkdir(parents=True, exist_ok=True)
    svg = ET.parse(SOURCE / 'Figure3.svg')
    graph = ET.parse(SOURCE / 'Figure3.drawio')
    cells = {cell.get('id'): cell for cell in graph.iter('mxCell')}
    for element in svg.getroot():
        tag = element.tag.split('}')[-1]
        if tag == 'defs':
            for marker in element.findall(f'{{{NS}}}marker'):
                new_length = 17 if slug == 'bold' else 21
                path = marker.find(f'{{{NS}}}path')
                marker.attrib.update(markerWidth=str(new_length+2), markerHeight=str(new_length+2), refX=str(new_length), refY=str(new_length/2))
                path.set('d', f'M0,0 L{new_length},{new_length/2} L0,{new_length} Z')
        cell = cells.get(element.get('id'))
        if cell is None:
            continue
        style = cell.get('style', '')
        geom = cell.find('mxGeometry')
        if tag == 'text':
            size = round(float(element.get('font-size')) * type_scale)
            lines = list(element)
            width, height = float(geom.get('width')), float(geom.get('height'))
            if element.get('id') == 'n5':
                width -= 32
            dx, dy = 0, 0
            if element.get('id') in ('n165', 'n173'):
                dy = 8
            if element.get('id') == 'n150':
                dx = 12
            if cell.get('value') == 'Inline edit':
                dx = -16
            if cell.get('value') == 'Customers':
                dy = -8
            if dx or dy:
                geom.set('x', str(float(geom.get('x'))+dx))
                geom.set('y', str(float(geom.get('y'))+dy))
                for span in lines:
                    span.set('x', str(float(span.get('x'))+dx))
            while size > 10:
                font = ImageFont.truetype(str(Path('C:/Windows/Fonts')/font_file), size)
                if max(font.getlength(span.text or '') for span in lines) <= width - 1 and len(lines)*size*1.08 <= height:
                    break
                size -= 1
            element.attrib.update({'font-family': family, 'font-size': str(size), 'font-weight': '900'})
            for i, span in enumerate(lines):
                baseline = float(geom.get('y'))+(height-(len(lines)-1)*1.12*size)/2+size*.34+i*1.12*size
                span.set('y', f'{baseline:.2f}')
            style = set_style(style, 'fontFamily', family)
            style = set_style(style, 'fontStyle', 0)  # The black face already supplies the weight.
            style = set_style(style, 'fontSize', size)
        if element.get('stroke-width') and element.get('stroke', 'none') != 'none':
            old = float(element.get('stroke-width'))
            scale = line_scale
            if element.get('stroke') in ('#E1E4E6','#B8BDC0','#E4DBE6'):
                scale = 1.0
            elif tag == 'rect' and float(element.get('width')) > 400:
                scale = 1 + (line_scale - 1)*.42
            new = round(old * scale, 2)
            element.set('stroke-width', str(new))
            style = set_style(style, 'strokeWidth', new)
            if element.get('marker-end'):
                style = set_style(style, 'endSize', 11 if slug=='bold' else 13)
        if tag == 'ellipse' and element.get('rx') in ('10.0','11.0') and element.get('fill') != '#E1E4E6':
            rx, ry = float(element.get('rx'))*node_scale, float(element.get('ry'))*node_scale
            element.attrib.update(rx=str(rx), ry=str(ry))
            geom.attrib.update(x=str(float(element.get('cx'))-rx),y=str(float(element.get('cy'))-ry),width=str(2*rx),height=str(2*ry))
        if style:
            cell.set('style', style)
    assert len(list(svg.iter(f'{{{NS}}}text'))) == 58
    svg.write(dest/'Figure3.svg', encoding='utf-8')
    graph.write(dest/'Figure3.drawio', encoding='utf-8', xml_declaration=True)
    save_json(dest/'layout.json', {**json.loads((SOURCE/'layout.json').read_text(encoding='utf8')), 'slug':slug, 'label':title})
    save_json(dest/'style.json', {'id':slug,'title':title,'heading':family,'body':family,'stage_line_width':round(6*line_scale,1)})

for profile in PROFILES:
    make(*profile)
