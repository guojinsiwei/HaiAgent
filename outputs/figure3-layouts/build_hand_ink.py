"""A restrained pen-drawn treatment of the corrected P1 master."""
import json
import math
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'P1-refined'
OUT = ROOT / 'P1-hand-ink'
NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
svg = ET.parse(SOURCE / 'Figure3.svg').getroot()
graph = ET.parse(SOURCE / 'Figure3.drawio')
native = graph.find('.//mxGraphModel/root')
cells = {node.get('id'):node for node in native}
elements = {node.get('id'):node for node in svg if node.get('id')}

def value(n):
    return f'{n:.2f}'.rstrip('0').rstrip('.')

def coords(p):
    return ' '.join(value(v) for v in p)

def attr(style, key, val):
    pattern = rf'(^|;){key}=[^;]*(?=;|$)'
    if re.search(pattern,style):
        return re.sub(pattern,lambda m:m[1]+key+'='+str(val),style)
    return style.rstrip(';')+';'+key+'='+str(val)+';'

def mid(a,b):
    return ((a[0]+b[0])/2, (a[1]+b[1])/2)

def curve(element,cell,points):
    # Same quadratic construction as mxPolyline.paintCurvedLine.
    parts = ['M'+coords(points[0])]
    for a,b in zip(points[1:-2],points[2:-1]):
        parts.append('Q'+coords(a)+' '+coords(mid(a,b)))
    parts.append('Q'+coords(points[-2])+' '+coords(points[-1]))
    element.tag=f'{{{NS}}}path'
    element.attrib.pop('points',None)
    element.set('d',' '.join(parts))
    element.set('stroke-linecap','butt' if element.get('stroke-dasharray') else 'round')
    geometry = cell.find('mxGeometry')
    if geometry is None:
        geometry=ET.SubElement(cell,'mxGeometry',{'as':'geometry','relative':'1'})
    for child in list(geometry): geometry.remove(child)
    for name,p in [('sourcePoint',points[0]),('targetPoint',points[-1])]:
        ET.SubElement(geometry,'mxPoint',{'as':name,'x':value(p[0]),'y':value(p[1])})
    turns=ET.SubElement(geometry,'Array',{'as':'points'})
    for p in points[1:-1]: ET.SubElement(turns,'mxPoint',x=value(p[0]),y=value(p[1]))
    cell.set('style',attr(cell.get('style',''),'curved',1))

def new_stroke(after,name,points,ink,width,dash=None):
    el=ET.Element(f'{{{NS}}}path',{'id':name,'fill':'none','stroke':ink,'stroke-width':str(width)})
    svg.insert(list(svg).index(elements[after])+1,el)
    style=f'edgeStyle=none;html=0;endArrow=none;strokeColor={ink};strokeWidth={width};'
    if dash:
        el.set('stroke-dasharray',f'{dash[0]} {dash[1]}')
        style+=f'dashed=1;dashPattern={dash[0]/width:.2f} {dash[1]/width:.2f};'
    cell=ET.Element('mxCell',id=name,parent='1',edge='1',style=style)
    native.insert(list(native).index(cells[after])+1,cell)
    curve(el,cell,points)

def ink_frame(key,amount):
    el,cell=elements[key],cells[key]
    x,y,w,h=(float(el.get(k)) for k in ('x','y','width','height'))
    ink,width=el.get('stroke'),float(el.get('stroke-width'))
    r=min(17,h*.15); k=amount; start=(x+w*.43,y-1.2*k)
    points=[start,(x+w*.68,y+1.65*k),(x+w-r,y-.75*k),(x+w+1.0*k,y),(x+w,y+r),
            (x+w-1.6*k,y+h*.27),(x+w+1.8*k,y+h*.66),(x+w,y+h-r),(x+w,y+h),
            (x+w-r,y+h+.5*k),(x+w*.64,y+h-1.5*k),(x+w*.26,y+h+1.6*k),(x+r,y+h),
            (x,y+h+.4*k),(x-0.6*k,y+h-r),(x+1.4*k,y+h*.60),(x-1.7*k,y+h*.26),
            (x,y+r),(x,y-.8*k),(x+r,y-.5*k),(x+w*.22,y+.55*k),start]
    el.set('stroke','none'); cell.set('style',attr(cell.get('style'),'strokeColor','none'))
    new_stroke(key,key+'-pen',points,ink,width,(8,7) if el.get('stroke-dasharray') else None)

# Original rectangles still carry their fill. The contours are native, adjustable curves.
for index,n in enumerate([11,12,49,88,2,3,4,123,125,236,192,193,194]):
    ink_frame(f'n{n}',1.5+index*.08 if index<4 else .68)

# Use identical bows for repeated maps so the routes remain comparable across stages.
for first in (16,53,92):
    for offset,bow in enumerate([-3.2,-3.8,3.5,-2.7,4.8,2.7,-3.2]):
        key='n'+str(first+offset); el=elements[key]
        a,b=[tuple(map(float,p.split(','))) for p in el.get('points').split()]
        xx,yy=mid(a,b); dx=b[0]-a[0];dy=b[1]-a[1]; length=math.hypot(dx,dy)
        curve(el,cells[key],[a,(xx-bow*dy/length,yy+bow*dx/length),b])

for n in (82,142,143,182,202,205,212,215):
    key=f'n{n}'; el=elements[key]
    p=[tuple(map(float,t.split(','))) for t in el.get('points').split()]
    if len(p)==2:
        a,b=p; px,py=mid(a,b); p=[a,(px,py+(4 if n==212 else -3)),b]
    else:
        # Keep the last tangent aligned to its target glyph while softening the bends.
        old=p; p=[old[0]]
        for a,b,c in zip(old,old[1:],old[2:]):
            for far in (a,c):
                dist=math.dist(far,b);t=min(10,dist*.33)/dist
                p.append((b[0]+(far[0]-b[0])*t,b[1]+(far[1]-b[1])*t))
        p.append(old[-1])
    curve(el,cells[key],p)

# Loose but legible titles and marginal comments, with original hard evidence in heavy type.
heading_ids={5,8,9,15,52,91,132,157,191}
notes={124,126,127,153,154,184,188,201}
for n in sorted(heading_ids|notes):
    key=f'n{n}';el=elements[key];cell=cells[key];geom=cell.find('mxGeometry')
    if n in (127,201):
        geom.set('y',value(float(geom.get('y'))+{127:7,201:-4}[n]))
    size=float(el.get('font-size')) + (1 if n in heading_ids else 2)
    if n == 201:
        size=21
    while ImageFont.truetype('C:/Windows/Fonts/segoeprb.ttf',int(size)).getlength(cell.get('value'))>float(geom.get('width'))-6:
        size-=1
    el.set('font-family','Segoe Print');el.set('font-weight','700');el.set('font-size',value(size))
    style=cell.get('style');style=attr(style,'fontFamily','Segoe Print');style=attr(style,'fontStyle',1)
    cell.set('style',attr(style,'fontSize',value(size)))
    span=list(el)[0];span.set('y',value(float(geom.get('y'))+float(geom.get('height'))*.5+size*.29))

# Short hand-ruled marks tie the two headings to their columns.
new_stroke('n8','trace-rule',[(33,144),(89,141.6),(160,145),(222,142.3)],'#45839C',2.8)
new_stroke('n9','mechanism-rule',[(632,144),(680,142.2),(756,144.4),(812,142.1)],'#45839C',2.8)

# Slightly uneven open pen-nib arrows, matched by native open arrowheads on the detail callouts.
for n in (142,143,82,182):
    el=elements[f'n{n}']; marker=el.get('marker-end'); marker_id=marker[5:-1]
    defs=svg.find(f'{{{NS}}}defs');base=defs.find(f"{{{NS}}}marker[@id='{marker_id}']")
    new_id=f'ink-tip-{n}'; m=ET.SubElement(defs,f'{{{NS}}}marker',dict(base.attrib,id=new_id,refX='17',refY='8'))
    ET.SubElement(m,f'{{{NS}}}path',{'d':'M2 1.3 Q9.5 4.8 17 8 Q10 12.0 2.8 15.6','fill':'none','stroke':el.get('stroke'),'stroke-width':'3.9','stroke-linecap':'round','stroke-linejoin':'round'})
    el.set('marker-end',f'url(#{new_id})')
    cell=cells[f'n{n}']; cell.set('style',attr(cell.get('style'),'endArrow','open'))

OUT.mkdir(exist_ok=True)
ET.ElementTree(svg).write(OUT/'Figure3.svg',encoding='utf-8')
graph.write(OUT/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
meta=json.loads((SOURCE/'layout.json').read_text(encoding='utf8'));meta.update(slug='P1-hand-ink',label='P1 钢笔手绘版',objects=len(native)-2)
style=json.loads((SOURCE/'style.json').read_text(encoding='utf8'));style.update(heading='Segoe Print',title='P1 钢笔手绘版')
for name,data in [('layout',meta),('style',style)]:
    (OUT/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
assert len(list(svg.iter(f'{{{NS}}}text')))==58
assert next(svg.iter(f'{{{NS}}}image')).get('href')==next(ET.parse(SOURCE/'Figure3.svg').iter(f'{{{NS}}}image')).get('href')
print(meta)
