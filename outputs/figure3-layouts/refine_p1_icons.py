"""Align the P1 icons and their connections in SVG and native draw.io together."""
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
BASE = ROOT / 'heavy-palette-study' / 'P1'
DEST = ROOT / 'P1-refined'
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
svg = ET.parse(BASE / 'Figure3.svg')
graph = ET.parse(BASE / 'Figure3.drawio')
shapes = {el.get('id'): el for el in svg.getroot() if el.get('id')}
cells = {el.get('id'): el for el in graph.iter('mxCell')}

def key(n):
    return f'n{n}'

def num(value):
    return f'{value:.3f}'.rstrip('0').rstrip('.')

def points(n):
    return [tuple(map(float, pair.split(','))) for pair in shapes[key(n)].get('points').split()]

def polyline(n, vertices):
    shapes[key(n)].set('points',' '.join(f'{num(x)},{num(y)}' for x,y in vertices))
    geometry = cells[key(n)].find('mxGeometry')
    for child in list(geometry):
        geometry.remove(child)
    for role, (x,y) in [('sourcePoint',vertices[0]),('targetPoint',vertices[-1])]:
        ET.SubElement(geometry,'mxPoint',{'as':role,'x':num(x),'y':num(y)})
    if len(vertices)>2:
        waypoints = ET.SubElement(geometry,'Array',{'as':'points'})
        for x,y in vertices[1:-1]:
            ET.SubElement(waypoints,'mxPoint',x=num(x),y=num(y))

def shift(n, dx, dy):
    el = shapes[key(n)]
    if el.tag == f'{{{NS}}}polyline':
        polyline(n,[(x+dx,y+dy) for x,y in points(n)])
        return
    coord = ('cx','cy') if el.tag==f'{{{NS}}}ellipse' else ('x','y')
    nodes = list(el) if el.tag==f'{{{NS}}}text' else [el]
    for node in nodes:
        for attr,delta in zip(coord,(dx,dy)):
            node.set(attr,num(float(node.get(attr))+delta))
    geometry = cells[key(n)].find('mxGeometry')
    for attr,delta in [('x',dx),('y',dy)]:
        geometry.set(attr,num(float(geometry.get(attr))+delta))

def remove(n):
    svg.getroot().remove(shapes[key(n)])
    graph.find('.//mxGraphModel/root').remove(cells[key(n)])

# Envelopes become true endpoints. Their vertical centres match the incoming
# edge; the arrow tips leave a small gap at the envelope outline.
for pair, line, envelope, flap in [((33,34),22,39,40), ((74,75),59,80,81), ((113,114),98,118,119)]:
    for dot in pair:
        remove(dot)
    start,end = points(line)
    polyline(line,[start,(483,end[1])])
    shift(envelope,0,7.975)
    shift(flap,0,7.975)
for n in (120,121):
    shift(n,11,6.65)
for n in (216,217):
    shift(n,0,2.15)
polyline(215,[(941,1225),(1082,1225)])

# The cursor points to the rim of the click target; the dotted loop exits above.
polyline(83,[(505+(x-487)*.72,651+(y-626)*.72) for x,y in points(83)])
for n in (84,85,86):
    shift(n,-6,4)

# Horizontal final segments make both candidate arrows meet the avatar at 9 o'clock.
polyline(142,[(937,299),(992,239.88),(1034,239.88)])
polyline(143,[(937,299),(992,362.88),(1034,362.88)])
for n in (150,151):
    current_x = float(list(shapes[key(n)])[0].get('x'))
    shift(n,1061.88-current_x,0)

# Centre the monitoring eye and its arrows on the same line as both avatar pairs.
for n in (174,175,176,177,178):
    shift(n,0,-8.42)
polyline(179,[(825,661.58),(863,661.58)])
polyline(180,[(938,661.58),(980,661.58)])
for n in (185,186,187):
    shift(n,-29,17)

# Bind the red cross to its grey branch and lift the label clear of both symbols.
for n in (209,210,211):
    shift(n,-139.9,-13.9)
shift(208,0,-7)

palette = {'#086BB2':'#226CA1','#DB8517':'#C88A22','#9F6519':'#865918',
           '#16846D':'#21846C','#167D68':'#196C57','#467E36':'#267350',
           '#B53629':'#A73836','#FFF0E8':'#FCF0ED','#ECF4F9':'#EDF4F8',
           '#E9F3E5':'#E9F4ED','#C9E3DD':'#CFE4DB','#E7A632':'#C99125'}
for el in svg.iter():
    for attr in ('fill','stroke'):
        if el.get(attr) in palette:
            el.set(attr,palette[el.get(attr)])
for cell in graph.iter('mxCell'):
    style = cell.get('style','')
    if 'image=data:' not in style and style:
        style = re.sub(r'#[0-9A-Fa-f]{6}',lambda m:palette.get(m[0],m[0]),style)
        if cell.get('id') in {'n82','n142','n143','n182'}:
            # mxGraph counts dash lengths in pen-width units, unlike SVG.
            stroke = float(shapes[cell.get('id')].get('stroke-width'))
            style = re.sub(r'dashPattern=[^;]+', f'dashPattern={6/stroke:.3f} {5/stroke:.3f}', style)
        if cell.get('id') in {'n82','n142','n143','n179','n180','n182'}:
            style = re.sub(r'endSize=[^;]+','endSize=6',style)
        cell.set('style',style)

DEST.mkdir(exist_ok=True)
svg.write(DEST/'Figure3.svg',encoding='utf-8')
graph.write(DEST/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
layout=json.loads((BASE/'layout.json').read_text(encoding='utf8'))
layout.update(slug='P1-refined',label='P1 钴蓝琥珀绿 · 图标对齐',objects=layout['objects']-6)
style=json.loads((BASE/'style.json').read_text(encoding='utf8'))
style.update(title='P1 钴蓝琥珀绿 · 图标对齐',colors=['#226CA1','#C88A22','#21846C'])
for name,data in [('style',style),('layout',layout)]:
    (DEST/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
assert len(list(svg.iter(f'{{{NS}}}text')))==58
print(DEST)
