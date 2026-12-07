from pathlib import Path
import copy,json,xml.etree.ElementTree as ET
from PIL import ImageFont
ROOT=Path(__file__).resolve().parent
ns={'__file__':str(ROOT/'build_compact_case.py')}
exec((ROOT/'build_compact_case.py').read_text(encoding='utf8').split('\nd=f.save_case')[0],ns)
base=ns['f']

profiles=[
 dict(id='01',name='蓝绿珊瑚',en='Blue · teal · coral',c=['#3F7F9E','#368A7B','#B66A61'],ink='#243A44',muted='#60747D',r=7,sw=1.0,font='Arial',head='Arial',frame='dash'),
 dict(id='02',name='暖色陶土',en='Amber · clay · rose',c=['#B78A32','#C4794D','#9C4B55'],ink='#3E332F',muted='#786B65',r=12,sw=1.06,font='Segoe UI',head='Segoe UI',frame='dash'),
 dict(id='03',name='低饱和紫绿',en='Lavender · sage · mauve',c=['#7D7AAE','#6F927D','#B57D8C'],ink='#343A47',muted='#707785',r=10,sw=.84,font='Arial',head='Arial',frame='dots'),
 dict(id='04',name='衬线森林',en='Forest · ochre · burgundy',c=['#2F6156','#A4864B','#8C4A5B'],ink='#293B34',muted='#68756D',r=1,sw=.83,font='Arial',head='Georgia',frame='solid'),
 dict(id='05',name='石墨灰',en='Graphite · print',c=['#565656','#7A7A7A','#222222'],ink='#252525',muted='#707070',r=0,sw=.89,font='Arial',head='Arial',frame='dash'),
 dict(id='06',name='技术蓝图',en='Navy · cyan · indigo',c=['#234E70','#328AA6','#5366A5'],ink='#233748',muted='#647A8C',r=0,sw=.82,font='Arial',head='Arial',shortfont='Consolas',frame='solid'),
]

def mix(hex,t):
    rgb=[int(hex[i:i+2],16) for i in (1,3,5)]
    return '#'+''.join(f'{round(v+(255-v)*t):02X}' for v in rgb)
fontfiles={
 'Arial':('arial.ttf','arialbd.ttf'),
 'Segoe UI':('segoeui.ttf','segoeuib.ttf'),
 'Georgia':('georgia.ttf','georgiab.ttf'),
 'Consolas':('consola.ttf','consolab.ttf')}

for p in profiles:
    f=copy.deepcopy(base);c1,c2,c3=p['c'];ink=p['ink'];muted=p['muted']
    mapping={
      '#172B37':ink,'#319ED1':c1,'#72B747':c2,'#B95FAE':c3,
      '#B7E5F5':mix(c1,.77),'#D9EDC7':mix(c2,.78),'#EFD1EA':mix(c3,.78),
      '#D3D7D9':'#CFD3D5' if p['id']!='05' else '#CDCDCD',
      '#9FC1D0':mix(c1,.46),'#BAD3DE':mix(c1,.65),
      '#536A77':muted,'#60717A':muted,'#6C7880':muted,'#969EA3':'#8B9297',
      '#DCECCB':mix(c1,.86),'#E6F2D8':mix(c1,.93),'#4E7836':c1,
      '#F1F8FC':mix(c1,.94),'#EFF7FB':mix(c1,.94),'#F1F7EA':mix(c2,.94),'#F7EFF6':mix(c3,.94),
      '#DDEECF':mix(c3,.90),'#DEF0CB':mix(c3,.85),'#527D37':c3,'#315526':c3,
      '#C95143':'#AA524B' if p['id']!='05' else '#444444',
      '#FDE5DE':'#F9EDE8' if p['id']!='05' else '#EFEFEF',
    }
    fonts={};fit=[]
    for o in f.items:
        for key in ['color','fill','stroke']:
            if key in o:o[key]=mapping.get(o[key],o[key])
        if 'sw' in o:
            o['sw']=round(o['sw']*p['sw'],2)
        if o['kind']=='rect' and o.get('r',0)>0:
            o['r']=p['r'] if o['w']>90 else min(p['r'],5)
            if o['x']==45 and o['y']==158:o['dash']=p['frame']!='solid'
        if o['kind']=='text':
            if o['s'].startswith('Solid: observed'):
                o['s']='Solid: observed route / evidence · Dashed: proposed\nFaded: retained evidence · Gray: untried route'
            ishead=o['s'].startswith(('Find the email','1   ','2   ','3   '))
            family=p['head'] if ishead else p['font']
            if p.get('shortfont') and len(o['s'])<25 and o['y']>170 and o['y']<1080:family=p['shortfont']
            fontpath=Path('C:/Windows/Fonts')/fontfiles[family][int(o['bold'])]
            while True:
                font=ImageFont.truetype(str(fontpath),o['size'])
                if all(font.getlength(s)<=o['w'] for s in o['s'].split('\n')) and o['size']*1.22*len(o['s'].split('\n'))<=o['h']+2:break
                o['size']-=1
                assert o['size']>=15,(family,o['s'])
            fonts[o['id']]=family;o['serif']=family=='Georgia'
    d=f.save_case('22-style-'+p['id'],p['name'],900,1310)
    svgfile=d/'Figure3.svg';svg=ET.parse(svgfile);svgroot=svg.getroot()
    mxfile=d/'Figure3.drawio';mx=ET.ElementTree(ET.fromstring(mxfile.read_text(encoding='utf-8')))
    for o in f.items:
        if o['kind']=='text':
            el=svgroot.find('.//*[@id="'+o['id']+'"]');el.set('font-family',fonts[o['id']])
            cell=mx.find('.//mxCell[@id="'+o['id']+'"]')
            style=cell.get('style').replace('fontFamily=Georgia;','fontFamily='+fonts[o['id']]+';').replace('fontFamily=Arial;','fontFamily='+fonts[o['id']]+';')
            cell.set('style',style)
        if o['kind']=='rect' and o['x']==45 and o['y']==158 and p['frame']=='dots':
            el=svgroot.find('.//*[@id="'+o['id']+'"]');el.set('stroke-dasharray','2 6')
            cell=mx.find('.//mxCell[@id="'+o['id']+'"]');cell.set('style',cell.get('style')+'dashPattern=2 6;')
    ET.register_namespace('','http://www.w3.org/2000/svg')
    svg.write(svgfile,encoding='utf-8',xml_declaration=True);mx.write(mxfile,encoding='utf-8',xml_declaration=True)
    # Check font metrics in the actual selected fonts, beyond the base export check.
    (d/'style.json').write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf8')
    (d/'font-fit.json').write_text('[]',encoding='utf8')
    record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
    record['mechanism_scope']='Style variant of the audited single-task semantic route schematic. Stage 2 is a proposed route; original screenshot pixels unchanged.'
    record['style']=p
    (d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print('Created six editable style variants.')
