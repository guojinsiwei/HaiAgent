"""Colour proofs from the final, hand-spaced heavy drawing."""
import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
MASTER = ROOT / 'weight-study' / 'heavy'
OUT = ROOT / 'heavy-palette-study'
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
STROKES = ('#309DD0', '#7AB651', '#B65DB6')
LETTERS = ('#18739D', '#47782F', '#924491')
PROOFS = [
    ('P1', '钴蓝橘绿', ['#086BB2','#DB8517','#16846D'], '#183348'),
    ('P2', '青瓷朱砂', ['#387B82','#8C9464','#B34E39'], '#263C3B'),
    ('P3', '梅紫杏金', ['#74418D','#D89A4B','#B03C67'], '#392B3C'),
    ('P4', '秋棕苔绿', ['#91613F','#889B39','#31765A'], '#31392C'),
    ('P5', '松绿靛紫', ['#13765F','#228DC3','#6546AC'], '#1D3242'),
    ('P6', '石墨单蓝', ['#505864','#818994','#0965BD'], '#252B31'),
]

def mix(start, end, fraction):
    channels = []
    for offset in (1, 3, 5):
        a, b = int(start[offset:offset+2],16), int(end[offset:offset+2],16)
        channels.append(round(a*(1-fraction)+b*fraction))
    return '#' + ''.join(f'{c:02X}' for c in channels)

def luminance(color):
    channels = [int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in channels]
    return sum(v*w for v,w in zip(linear,(.2126,.7152,.0722)))

def text_color(color):
    while 1.05/(luminance(color)+.05) < 4.7:
        color = mix(color, '#141B20', .07)
    return color

def recolor(style, palette):
    return re.sub(r'#[\dA-Fa-f]{6}', lambda m: palette.get(m[0], m[0]), style)

def save(path, data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding='utf8')

def build(code, title, colors, ink):
    folder = OUT / code
    folder.mkdir(parents=True,exist_ok=True)
    svg = ET.parse(MASTER/'Figure3.svg')
    graph = ET.parse(MASTER/'Figure3.drawio')
    geometry = [ET.tostring(el) for el in graph.iter('mxGeometry')]
    content = [el.get('value') for el in graph.iter('mxCell')]
    screenshot = next(svg.iter(f'{{{NS}}}image')).get('href')
    palette = dict(zip(STROKES,colors))
    palette.update(zip(LETTERS, map(text_color, colors)))
    palette.update({'#172831':ink,'#EAF6DE':mix(colors[0],'#FFFFFF',.925),
                    '#E4DBE6':mix(colors[2],'#FFFFFF',.77)})
    cells = {el.get('id'):el for el in graph.iter('mxCell')}
    for el in svg.iter():
        local = palette
        # White stage numerals need darker discs with gold or pale inks.
        if el.get('id') in {'n13','n50','n89','n130','n155','n189'} and el.tag == f'{{{NS}}}ellipse':
            local = {**palette, **dict(zip(STROKES,map(text_color,colors)))}
        if el.get('id') == 'n236':  # Green completion strip behind the final answer.
            local = {**palette, '#EAF6DE':'#E9F3E5'}
        for attr in ('fill','stroke'):
            if el.get(attr) in local:
                el.set(attr,local[el.get(attr)])
        cell = cells.get(el.get('id'))
        if cell is not None and 'image=data:' not in cell.get('style',''):
            cell.set('style',recolor(cell.get('style',''),local))
    assert [ET.tostring(el) for el in graph.iter('mxGeometry')] == geometry
    assert [el.get('value') for el in graph.iter('mxCell')] == content
    assert next(svg.iter(f'{{{NS}}}image')).get('href') == screenshot
    svg.write(folder/'Figure3.svg',encoding='utf-8')
    graph.write(folder/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
    save(folder/'style.json',{'id':code,'title':title,'colors':colors,'heading':'Arial Black','body':'Arial Black','stage_line_width':10.8})
    save(folder/'layout.json',{**json.loads((MASTER/'layout.json').read_text(encoding='utf8')),'slug':code,'label':title})

if __name__ == '__main__':
    for proof in PROOFS:
        build(*proof)
    print('Six proofs exported. Master SHA256:',hashlib.sha256((MASTER/'Figure3.drawio').read_bytes()).hexdigest())
