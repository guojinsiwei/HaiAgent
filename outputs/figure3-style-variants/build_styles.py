from pathlib import Path
import json,copy,re,hashlib,xml.etree.ElementTree as ET
from PIL import ImageFont

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent/'figure3-layouts'/'variants'/'02-central-orbit'
NS='http://www.w3.org/2000/svg'; ET.register_namespace('',NS)
items=json.loads((BASE/'geometry.json').read_text(encoding='utf-8'))
byid={o['id']:o for o in items}
palettes=[
dict(name='深蓝青绿',ink='#19313B',muted='#596B73',taskAccent='#245D79',taskWash='#EDF5F9',evolutionAccent='#5C568A',evolutionWash='#F2F0F8',revisedAccent='#296B58',revisedWash='#ECF5EF',experienceAccent='#856821',experienceWash='#FCF6E6',stallAccent='#A34F43',background='#FFFFFF'),
dict(name='暖灰陶土',ink='#332D28',muted='#6D655E',taskAccent='#4E626E',taskWash='#F0F3F4',evolutionAccent='#8C5946',evolutionWash='#F8EEE8',revisedAccent='#51694A',revisedWash='#F0F4EB',experienceAccent='#80662B',experienceWash='#FBF5E8',stallAccent='#A24C45',background='#FFFEFB'),
dict(name='靛蓝紫',ink='#262C3D',muted='#626778',taskAccent='#3B528F',taskWash='#EEF2FB',evolutionAccent='#79528C',evolutionWash='#F5EFF8',revisedAccent='#2D736B',revisedWash='#EAF5F2',experienceAccent='#82682A',experienceWash='#FCF6E8',stallAccent='#A54B59',background='#FFFFFF'),
dict(name='石墨灰',ink='#292D32',muted='#646A70',taskAccent='#454F5A',taskWash='#F0F2F4',evolutionAccent='#625C68',evolutionWash='#F3F1F5',revisedAccent='#486257',revisedWash='#EFF4F1',experienceAccent='#75664A',experienceWash='#F8F4EC',stallAccent='#87534E',background='#FCFCFC')]
fonts={
'Arial':('arial.ttf','arialbd.ttf'), 'Segoe UI':('segoeui.ttf','segoeuib.ttf'),
'Cambria':('cambria.ttc','cambriab.ttf'), 'Georgia':('georgia.ttf','georgiab.ttf'),
'Calibri':('calibri.ttf','calibrib.ttf'), 'Times New Roman':('times.ttf','timesbd.ttf')}
extra=ROOT/'extra-palettes.json'
if extra.exists():palettes+=json.loads(extra.read_text(encoding='utf-8'))
def luminance(h):
    cs=[int(h[i:i+2],16)/255 for i in (1,3,5)]
    a=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in cs]
    return sum(x*y for x,y in zip(a,[.2126,.7152,.0722]))
def contrast(a,b):
    aa,bb=sorted([luminance(a),luminance(b)]);return (bb+.05)/(aa+.05)
manifest=[]
base_svg=(BASE/'Figure3.svg').read_text(encoding='utf-8');base_xml=(BASE/'Figure3.drawio').read_text(encoding='utf-8')
base_geo=[ET.tostring(e) for e in ET.fromstring(base_xml).iter('mxGeometry')]
for i,p in enumerate(palettes):
    head,body='Georgia','Arial'
    slug=f'{i+1:02d}';dest=ROOT/'variants'/slug;dest.mkdir(parents=True,exist_ok=True)
    label=f'{slug} {p["name"]}'
    mapping={'#263745':p['ink'],'#60717C':p['muted'],'#527E9E':p['taskAccent'],'#F1F6F9':p['taskWash'],
      '#8065A4':p['evolutionAccent'],'#F4F0F8':p['evolutionWash'],'#397D68':p['revisedAccent'],'#EDF5F0':p['revisedWash'],
      '#9A7C38':p['experienceAccent'],'#FFFAEA':p['experienceWash'],'#B46A5D':p['stallAccent'],
      '#D8C899':p['experienceAccent'],'white':p['background']}
    svg=ET.fromstring(base_svg);mx=ET.fromstring(base_xml);fontspec={};adjustments=[]
    for o in items:
        if o['kind']!='text':continue
        family=head if o.get('serif') else body
        if o['s'] in ['S','P','M']:family='Arial'
        size=o['size'];lines=o['s'].split('\n')
        while True:
            ff=ImageFont.truetype('C:/Windows/Fonts/'+fonts[family][int(o['bold'])],size)
            if max(ff.getlength(s) for s in lines)<=o['w']-1 and len(lines)*size*1.22<=o['h']+2:break
            size-=1
            if size<22:raise ValueError((label,o['s'],'font too small'))
        if size!=o['size']:adjustments.append({'id':o['id'],'text':o['s'],'before':o['size'],'after':size})
        fontspec[o['id']]={'family':family,'size':size,'fontfile':fonts[family][int(o['bold'])]}
    factor=1
    for e in svg.iter():
        for attr in ['fill','stroke']:
            if e.get(attr) in mapping:e.set(attr,mapping[e.get(attr)])
        if e.get('stroke-width'):e.set('stroke-width',str(round(float(e.get('stroke-width'))*factor,2)))
        if e.tag==f'{{{NS}}}text':
            o=byid[e.get('id')];f=fontspec[o['id']];size=f['size'];e.set('font-family',f['family']);e.set('font-size',str(size))
            spans=list(e);lh=size*1.22;top=o['y']+(o['h']-len(spans)*lh)/2
            for j,t in enumerate(spans):t.set('y',str(top+size+j*lh))
    for c in mx.iter('mxCell'):
        style=c.get('style')
        if not style:continue
        pairs={part.split('=',1)[0]:part.split('=',1)[1] for part in style.split(';') if '=' in part}
        bare=[part for part in style.split(';') if part and '=' not in part]
        for k,v in list(pairs.items()):
            if v in mapping:pairs[k]=mapping[v]
        if 'strokeWidth' in pairs:pairs['strokeWidth']=str(round(float(pairs['strokeWidth'])*factor,2))
        if c.get('id') in fontspec:
            spec=fontspec[c.get('id')];pairs['fontFamily']=spec['family'];pairs['fontSize']=str(spec['size'])
        c.set('style',';'.join(bare+[k+'='+v for k,v in pairs.items()])+';')
    mx.find('diagram').set('name',label);mx.find('diagram').set('id','style-'+slug)
    mx.find('.//mxGraphModel').set('background',p['background'])
    assert [ET.tostring(e) for e in mx.iter('mxGeometry')]==base_geo,'layout changed'
    before=[c.get('value') for c in ET.fromstring(base_xml).iter('mxCell') if c.get('value')]
    after=[c.get('value') for c in mx.iter('mxCell') if c.get('value')]
    assert before==after,'content changed'
    ET.indent(svg);ET.ElementTree(svg).write(dest/'Figure3.svg',encoding='utf-8',xml_declaration=True)
    ET.indent(mx);ET.ElementTree(mx).write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
    record={'slug':slug,'label':label,'palette':p,'heading_font':head,'body_font':body,'fontspec':fontspec,'font_adjustments':adjustments,
      'width':1600,'height':1200,'stroke_factor':factor,'layout_unchanged':True,'content_unchanged':True,
      'text_fit_issues':[], 'contrast':{k:round(contrast(p[k+'Accent'],p[k+'Wash']),2) for k in ['task','evolution','revised','experience']}}
    (dest/'style.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    manifest.append({k:v for k,v in record.items() if k not in ['fontspec']})
(ROOT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'source-lock.json').write_text(json.dumps({'base':str(BASE),'sha256':{n:hashlib.sha256((BASE/n).read_bytes()).hexdigest() for n in ['Figure3.drawio','Figure3.svg','geometry.json']},'geometry_unchanged_in_all_variants':True,'content_unchanged_in_all_variants':True},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps([{'style':m['slug'],'font_adjustments':len(m['font_adjustments']),'contrast':m['contrast']} for m in manifest]))
