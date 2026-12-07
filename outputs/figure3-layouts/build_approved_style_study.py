"""Make color and type proofs from the approved editable Figure 3."""
from pathlib import Path
from copy import deepcopy
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
MASTER = ROOT / 'variants' / '26-reference-case-story'
OUT = ROOT / 'approved-style-study'
SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)

# Stage strokes, stage lettering, prompt paper, final check, unresolved status and ink.
PALETTES = {
    'A': ('明亮原色', ['#309DD0', '#7AB651', '#B65DB6'], ['#18739D', '#47782F', '#924491'], '#EAF6DE', '#467E36', '#B53629', '#FFF0E8', '#172831'),
    'B': ('海蓝珊瑚', ['#317C9B', '#30958D', '#D07866'], ['#275C78', '#236B65', '#9F5144'], '#E3F2F1', '#377D67', '#AB4945', '#FCF0EA', '#203B48'),
    'C': ('靛蓝赭金', ['#5868A6', '#BE883E', '#8C6298'], ['#465282', '#815B21', '#704D7C'], '#F4EDD9', '#507146', '#A1403B', '#FFF2E8', '#2E3143'),
    'D': ('森绿莓紫', ['#367C69', '#60899D', '#A45A79'], ['#285C4F', '#44697B', '#844560'], '#EBF1E6', '#4D7C45', '#A54248', '#F9EDEC', '#263A33'),
}
TYPE = {'1': ('Segoe UI', 'Segoe UI'), '2': ('Georgia', 'Cambria')}
FONT_FILES = {'Segoe UI': 'segoeuib.ttf', 'Georgia': 'georgiab.ttf', 'Cambria': 'cambriab.ttf'}
STAGES = ['#309DD0', '#7AB651', '#B65DB6']
CHECKS = {'n120', 'n234', 'n237'}

def read_json(path):
    return json.loads(path.read_text(encoding='utf8'))

def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')

def main():
    master_svg = ET.parse(MASTER / 'Figure3.svg').getroot()
    master_graph = ET.parse(MASTER / 'Figure3.drawio').getroot()
    geometry = {part['id']: part for part in read_json(MASTER / 'geometry.json')}
    embedded = next(master_svg.iter(f'{{{SVG}}}image')).get('href')
    for group, palette in PALETTES.items():
        title, colors, letters, paper, success, alert, alert_paper, ink = palette
        common = dict(zip(STAGES, colors))
        common.update({'#172831': ink, '#D14B3B': alert, '#FFF0E8': alert_paper,
                       '#EAF6DE': paper, '#649047': letters[0], '#5A913A': letters[0],
                       '#628F42': success, '#456D2C': success, '#69747B': '#56646C', '#AAB1B5': '#90999E'})
        for variant, (heading, body) in TYPE.items():
            slug = group + variant
            dest = OUT / slug
            dest.mkdir(parents=True, exist_ok=True)
            svg, graph = deepcopy(master_svg), deepcopy(master_graph)
            cells = {cell.get('id'): cell for cell in graph.iter('mxCell')}
            for el in svg.iter():
                object_id = el.get('id')
                cell = cells.get(object_id)
                style = cell.get('style', '') if cell is not None else ''
                colors_here = common.copy()
                if object_id in CHECKS:
                    colors_here[STAGES[1]] = success
                if el.tag == f'{{{SVG}}}text':
                    shape = geometry[object_id]
                    colors_here.update(zip(STAGES, letters))
                    family = heading if shape['size'] >= 27 and shape['s'] not in ['?', '='] else body
                    size = shape['size']
                    lines = shape['s'].splitlines()
                    while size > 10:
                        font = ImageFont.truetype('C:/Windows/Fonts/' + FONT_FILES[family], size)
                        if max(font.getlength(line) for line in lines) <= shape['w'] and len(lines) * size * 1.22 <= shape['h'] + 2:
                            break
                        size -= 1
                    el.set('font-family', family)
                    el.set('font-size', str(size))
                    for i, span in enumerate(el):
                        baseline = shape['y'] + (shape['h'] - len(lines)*size*1.22)/2 + size + i*size*1.22
                        span.set('y', str(round(baseline, 3)))
                    if shape['s'] == 'Inline edit':
                        # Keep the end of this label clear of the adjacent red cross.
                        for span in el:
                            span.set('x', str(float(span.get('x')) - 40))
                        geo = cell.find('mxGeometry')
                        geo.set('x', str(float(geo.get('x')) - 40))
                    style = re.sub(r'fontFamily=[^;]*', 'fontFamily=' + family, style)
                    style = re.sub(r'fontSize=[^;]*', 'fontSize=' + str(size), style)
                for attr in ('fill', 'stroke'):
                    if el.get(attr) in colors_here:
                        el.set(attr, colors_here[el.get(attr)])
                if cell is not None and 'shape=image;' not in style:
                    style = re.sub(r'#[0-9A-Fa-f]{6}', lambda m: colors_here.get(m.group(0), m.group(0)), style)
                    cell.set('style', style)
            assert next(svg.iter(f'{{{SVG}}}image')).get('href') == embedded
            assert len(cells) == len(list(master_graph.iter('mxCell')))
            ET.ElementTree(svg).write(dest/'Figure3.svg', encoding='utf-8', xml_declaration=False)
            ET.ElementTree(graph).write(dest/'Figure3.drawio', encoding='utf-8', xml_declaration=True)
            write_json(dest/'style.json', {'id': slug, 'title': title, 'colors': colors, 'heading': heading, 'body': body})
            write_json(dest/'layout.json', {**read_json(MASTER/'layout.json'), 'slug': slug, 'label': title})
    print('Exported 8 editable pairs from '+hashlib.sha256((MASTER/'Figure3.drawio').read_bytes()).hexdigest()[:12])

if __name__ == '__main__':
    main()
