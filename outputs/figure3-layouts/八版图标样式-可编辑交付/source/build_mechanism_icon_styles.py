from pathlib import Path
import copy,json,math,re,hashlib,xml.etree.ElementTree as ET
from urllib.parse import quote
from PIL import ImageFont
ROOT=Path(__file__).resolve().parent;ASSETS=ROOT/'icon-assets'
ns={'__file__':str(ROOT/'build_case_mechanism_columns.py')}
exec((ROOT/'build_case_mechanism_columns.py').read_text(encoding='utf8').split('\nd=f.save_case')[0],ns)
base=ns['f']
SVG='http://www.w3.org/2000/svg';ET.register_namespace('',SVG)
profiles=[
 dict(id='01',name='海蓝珊瑚',en='Ocean / coral',c=['#2E6F95','#2E8B7D','#B96F63'],ink='#243A44',font='Arial',head='Arial',arrow='block',radius=9,weight=1.02,library='lucide',round=True,frame='dash'),
 dict(id='02',name='靛蓝琥珀',en='Indigo / amber',c=['#5868A6','#C08A3E','#7A5396'],ink='#30364B',font='Segoe UI',head='Segoe UI',arrow='hollow',radius=8,weight=1.07,library='lucide',round=False,frame='dots'),
 dict(id='03',name='森林书刊',en='Forest / editorial',c=['#37635A','#9B7D3D','#8B4D61'],ink='#293B34',font='Arial',head='Georgia',arrow='open',radius=1,weight=.96,library='phosphor',round=False,frame='solid'),
 dict(id='04',name='紫灰鼠尾草',en='Lavender / sage',c=['#7974A6','#668C7A','#B27689'],ink='#3A3D4B',font='Calibri',head='Calibri',arrow='block',radius=15,weight=1.02,library='phosphor',round=True,frame='dots'),
 dict(id='05',name='深海青金',en='Deep sea / gold',c=['#244E69','#318D9A','#B18A46'],ink='#233844',font='Arial',head='Arial',arrow='classic',radius=0,weight=1.12,library='lucide',round=False,frame='solid'),
 dict(id='06',name='陶土橄榄',en='Terracotta / olive',c=['#AA7350','#838B54','#9C5360'],ink='#443831',font='Segoe UI',head='Segoe UI',arrow='classic',radius=16,weight=1.07,library='phosphor',round=True,frame='dash'),
 dict(id='07',name='石墨蓝',en='Graphite / blue',c=['#3F4B57','#5C7890','#284B65'],ink='#27333C',font='Arial',head='Arial',arrow='hollow',radius=2,weight=1.05,library='lucide',round=False,frame='solid'),
 dict(id='08',name='经典墨黑',en='Ink / monochrome graphics',c=['#444444','#777777','#222222'],ink='#222222',font='Arial',head='Times New Roman',arrow='open',radius=0,weight=1.02,library='lucide',round=False,frame='dash'),
]
fonts={'Arial':('arial.ttf','arialbd.ttf'),'Segoe UI':('segoeui.ttf','segoeuib.ttf'),'Georgia':('georgia.ttf','georgiab.ttf'),'Calibri':('calibri.ttf','calibrib.ttf'),'Times New Roman':('times.ttf','timesbd.ttf')}
def mix(c,t):return '#'+''.join(f'{round(int(c[i:i+2],16)*(1-t)+255*t):02X}' for i in (1,3,5))

custom={
 'person':'<circle cx="12" cy="7" r="4" fill="white"/><path d="M4 22v-2a8 8 0 0 1 16 0v2Z" fill="white"/>',
 'tag':'<path d="M3 3h8l10 10-8 8L3 11Z"/><circle cx="7.5" cy="7.5" r="1"/>',
 'star':'<path d="m12 2 3 6.2 6.8 1-4.9 4.8 1.2 6.8L12 17.6 5.9 20.8 7.1 14 2.2 9.2l6.8-1Z"/>',
 'mail':'<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m3 6 9 7 9-7"/>',
 'shield':'<path d="M12 2 3 6v6c0 5 5 8.5 9 10 4-1.5 9-5 9-10V6Z"/><path d="m7 12 3 3 7-7"/>',
}
icon_specs=[
 ('person','person',162,458,36,'a'),('person','person',457,458,36,'a'),
 ('mouse-pointer-click','cursor-click',536,906,38,'a'),
 ('files','files',282,1467,36,'b'),
 ('files','files',782,407,38,'a'),
 ('scan-eye','eye',1006,807,38,'a'),
 ('notebook-pen','notebook',808,1343,34,'b'),
 ('tag','tag',766,1817,38,'c'),('star','star',766,1900,38,'c'),('mail','mail',766,1983,38,'c'),
 ('shield','shield',781,2104,40,'c'),
]
catalog=json.loads((ASSETS/'sources.json').read_text(encoding='utf8'))

def icon_svg(name,lib,color,size):
    if name in custom:
        fill=mix(color,.84) if lib=='phosphor' else 'white'
        body=custom[name].replace('fill="white"',f'fill="{fill}"')
        return f'<svg xmlns="{SVG}" viewBox="0 0 24 24" width="{size}" height="{size}" fill="{fill}" stroke="{color}" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round">{body}</svg>'
    source=ASSETS/(lib+'-'+name+'.svg')
    raw=source.read_bytes();sha=hashlib.sha256(raw).hexdigest()
    assert any(s['library']==lib and s['name']==name and s['sha256']==sha for s in catalog)
    node=ET.fromstring(raw);node.set('width',str(size));node.set('height',str(size));node.set('color',color)
    if lib=='lucide':node.set('stroke-width','2.4')
    return ET.tostring(node,encoding='unicode').replace('currentColor',color)

def rounded_path(pts,r=10):
    out=[f'M{pts[0][0]} {pts[0][1]}']
    for i in range(1,len(pts)-1):
        a,b,c=pts[i-1],pts[i],pts[i+1]
        la=math.dist(a,b);lc=math.dist(b,c);rr=min(r,la/3,lc/3)
        if min(la,lc)==0:continue
        p=(b[0]+(a[0]-b[0])*rr/la,b[1]+(a[1]-b[1])*rr/la)
        q=(b[0]+(c[0]-b[0])*rr/lc,b[1]+(c[1]-b[1])*rr/lc)
        out.extend([f'L{p[0]} {p[1]}',f'Q{b[0]} {b[1]} {q[0]} {q[1]}'])
    out.append(f'L{pts[-1][0]} {pts[-1][1]}');return ' '.join(out)

for p in profiles:
    f=copy.deepcopy(base);c1,c2,c3=p['c']
    # Replace circular candidate/action nodes and the three evidence checkmarks by semantic icons.
    centers=[(180,476),(475,476),(555,925),(300,1485),(785,1836),(785,1919),(785,2002)]
    filtered=[]
    for o in f.items:
        drop=False
        if o['kind']=='ellipse':drop=any(abs(o['x']+o['w']/2-x)<.1 and abs(o['y']+o['h']/2-y)<.1 for x,y in centers)
        if o['kind']=='line' and not o['arrow'] and len(o['pts'])==3:
            drop=any(abs(o['pts'][0][0]-(x-8))<.1 and abs(o['pts'][0][1]-y)<.1 for x,y in centers[4:])
        if not drop:filtered.append(o)
    f.items=filtered
    mapping={'#243A44':p['ink'],'#3F7F9E':c1,'#368A7B':c2,'#B66A61':c3,
       '#637781':'#63717A' if p['id']!='08' else '#6A6A6A',
       '#EDF5F8':mix(c1,.935),'#EDF6F2':mix(c2,.935),'#FAEFEC':mix(c3,.935),
       '#C8D3D8':mix(c1,.69),'#AA524B':'#AA524B' if p['id']!='08' else '#555555'}
    families={}
    for o in f.items:
        for key in ['color','fill','stroke']:
            if key in o:o[key]=mapping.get(o[key],o[key])
        if 'sw' in o:o['sw']=round(o['sw']*p['weight'],2)
        if o['kind']=='rect' and o.get('r',0)>0:o['r']=p['radius']
        if o['kind']=='rect' and o['x'] in (40,730) and o['y']==252:o['dash']=p['frame']!='solid'
        if o['kind']=='text':
            if o['s'].startswith('Known: review'):o.update(x=830,w=444)
            if o['s']=='Review #351 + candidate set':o.update(x=851,w=372)
            if o['s'].startswith('Visible evidence supports'):o.update(x=836,w=438)
            headline=o['y'] in (42,201,275,755,1235,1715)
            family=p['head'] if headline else p['font'];families[o['id']]=family
            file=Path('C:/Windows/Fonts')/fonts[family][int(o['bold'])]
            while True:
                font=ImageFont.truetype(str(file),o['size'])
                if all(font.getlength(s)<=o['w'] for s in o['s'].split('\n')) and len(o['s'].split('\n'))*o['size']*1.22<=o['h']+2:break
                o['size']-=1;assert o['size']>=19,(p['id'],o['s'])
            o['serif']=family=='Georgia'
    d=f.save_case('25-icon-style-'+p['id'],p['name'],1360,2260)
    svg=ET.ElementTree(ET.fromstring((d/'Figure3.svg').read_text(encoding='utf8')));sr=svg.getroot()
    mx=ET.ElementTree(ET.fromstring((d/'Figure3.drawio').read_text(encoding='utf8')));mr=mx.find('.//root')
    for o in f.items:
        el=sr.find('.//*[@id="'+o['id']+'"]');cell=mr.find('mxCell[@id="'+o['id']+'"]')
        if o['kind']=='text':
            el.set('font-family',families[o['id']]);cell.set('style',re.sub('fontFamily=[^;]+','fontFamily='+families[o['id']],cell.get('style')))
        if o['kind']=='line' and o['arrow']:
            style=cell.get('style');kind='block' if p['arrow']=='hollow' else p['arrow']
            style=re.sub('endArrow=[^;]+','endArrow='+kind,style)
            style=re.sub('endSize=[^;]+','endSize=12',style)
            style=style.replace('rounded=0','rounded='+str(int(p['round'])))+'endFill='+('0' if p['arrow']=='hollow' else '1')+';'
            cell.set('style',style)
            el.set('stroke-linecap','round' if p['round'] else 'butt')
            if p['round'] and len(o['pts'])>2:
                el.tag='{'+SVG+'}path';el.attrib.pop('points',None);el.set('d',rounded_path(o['pts']))
        if o['kind']=='rect' and o['x'] in (40,730) and o['y']==252 and p['frame']=='dots':
            el.set('stroke-dasharray','3 7');cell.set('style',cell.get('style')+'dashPattern=3 7;')
    for marker in sr.findall('.//{'+SVG+'}marker'):
        path=marker.find('{'+SVG+'}path');color=path.get('fill')
        marker.set('markerWidth','16');marker.set('markerHeight','14');marker.set('refX','13');marker.set('refY','6')
        if p['arrow']=='open':path.set('d','M1 1 L13 6 L1 11');path.set('fill','none');path.set('stroke',color);path.set('stroke-width','2.8')
        elif p['arrow']=='hollow':path.set('d','M1 1 L13 6 L1 11 Z');path.set('fill','white');path.set('stroke',color);path.set('stroke-width','2.1')
        elif p['arrow']=='classic':path.set('d','M0 0 L14 6 L0 12 L3.5 6 Z')
        else:path.set('d','M0 0 L13 6 L0 12 Z')
    used=[]
    for i,(luc,phos,x,y,size,role) in enumerate(icon_specs):
        name=luc if p['library']=='lucide' else phos;color={'a':c1,'b':c2,'c':c3}[role]
        raw=icon_svg(name,p['library'],color,size);el=ET.fromstring(raw);el.set('x',str(x));el.set('y',str(y));el.set('id','icon'+str(i));sr.append(el)
        cell=ET.SubElement(mr,'mxCell',id='icon'+str(i),vertex='1',parent='1',style='shape=image;imageAspect=0;aspect=fixed;image=data:image/svg+xml,'+quote(raw,safe='')+';')
        ET.SubElement(cell,'mxGeometry',x=str(x),y=str(y),width=str(size),height=str(size),attrib={'as':'geometry'})
        used.append(dict(name=name,library='custom' if name in custom else p['library'],x=x,y=y,size=size))
    svg.write(d/'Figure3.svg',encoding='utf-8',xml_declaration=True);mx.write(d/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
    (d/'style.json').write_text(json.dumps({**p,'icons':used},ensure_ascii=False,indent=2),encoding='utf8')
    (d/'font-fit.json').write_text('[]',encoding='utf8')
    record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
    record['mechanism_scope']='Unchanged case/mechanism mapping from version 24; eight appearance variants; original screenshot pixels preserved; no robot icons.'
    (d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print('Eight icon/typography/arrow styles created.')
