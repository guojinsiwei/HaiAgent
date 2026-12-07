from common import *
import copy, re, urllib.parse, xml.etree.ElementTree as ET
from PIL import ImageFont

base=json.loads((ROOT/'variants/07-reference-modular/geometry.json').read_text())
assets=ROOT/'icon-assets'
for mode in ['08-editorial-icons','09-technical-icons']:
    classic=mode.startswith('08');f=Fig();f.items=copy.deepcopy(base)
    idx={o['id']:o for o in f.items}
    ink='#302F2B' if classic else '#263143'
    colors={'#243C61':ink,'#4D7DA3':'#536B82' if classic else '#586CB0','#7961AB':'#536B82' if classic else '#795BA5','#328574':'#536B82' if classic else '#3D8B86','#B28B32':'#A17445' if classic else '#B27643','#263745':ink,'#60717C':'#72716C' if classic else '#637183'}
    removed={'n2','n7'} if classic else {'n2'}
    f.items=[o for o in f.items if o['id'] not in removed]
    for o in f.items:
        for k in ['color','stroke']:
            if o.get(k) in colors:o[k]=colors[o[k]]
        if o['kind'] in ['rect','ellipse']:
            o['sw']=1.6 if classic else 1.8
            if o['kind']=='rect':o['r']=0 if classic else 6
            if o['id'] not in ['n36','n72']:o['fill']='white'
        if o['kind']=='line':o['sw']=1.8 if classic else 2.3
        if o['kind']=='text':
            o['font']=('Times New Roman' if o['bold'] else 'Calibri') if classic else ('Bahnschrift' if o['bold'] else 'Segoe UI')
    # Light typographic sections and open boundaries replace the previous nested pills.
    for x,w in [(68,1030),(1190,750)]:f.line([(x,143),(x+w,143)],'#D6D2C9' if classic else '#DCE0E8',1.4,False)
    if classic:
        for pts in [[(90,391),(74,391),(74,742),(360,742)],[(770,280),(840,280),(840,740)]]:f.line(pts,'#D6D2C9',1.2,False)
    else:
        idx['n7'].update(stroke='#D5DAE3',dash=True,r=14,sw=1.3)
    idx['n30'].update(kind='rect',r=0 if classic else 8,fill='white',stroke='#C7C8CA',sw=1.5)
    idx['n32']['pts'][-1]=[900,675]
    idx['n34']['pts'][0]=[900,350]
    idx['n31'].update(y=491,h=78,bold=False,font='Calibri' if classic else 'Segoe UI')
    for oid in ['n11','n13','n15']:
        idx[oid].update(x=507,w=230,align='left',size=27 if classic else 25)
    idx['n22'].update(x=176,y=440,w=180,size=26,align='left')
    idx['n8'].update(size=28)
    idx['n9'].update(size=24)
    idx['n40']['s']='Training trace 01';idx['n44']['s']='Training trace 02';idx['n48']['s']='Training trace n'
    idx['n50'].update(w=345)
    titles={'n57':'1  Propose graph','n60':'2  Check fragment','n63':'3  Select workflow','n66':'4  Run later tasks'}
    for oid,s in titles.items():
        o=idx[oid];o.update(s=s,x=o['x']+49,w=265,size=26)
    idx['n61']['s']='Parent vs. candidate\nSame frozen real input'
    # Consistent icon roles in both treatments.
    icons=[('scan-eye','eye',451,307,46,colors['#4D7DA3']),('route','path',451,465,46,colors['#7961AB']),('mouse-pointer-click','cursor-click',451,625,46,colors['#328574']),('notebook-pen','notebook',120,448,44,colors['#B28B32']),('monitor','monitor',942,370,96,ink),('network','graph',1211,594,36,colors['#7961AB']),('git-compare-arrows','scales',1606,594,36,colors['#4D7DA3']),('circle-check','check-circle',1606,790,36,colors['#328574']),('repeat-2','arrows-clockwise',1211,790,36,colors['#B28B32']),('files','files',1740,317,60,ink),('bot','robot',350,307,46,ink)]
    # All new labels use the selected font too.
    for o in f.items:
        if o['kind']=='text' and 'font' not in o:o['font']='Calibri' if classic else 'Segoe UI'
    seen=set()
    for i,o in enumerate(f.items):
        if o['id'] in seen:o['id']='extra'+str(i)
        seen.add(o['id'])
    dest=f.save(mode,'细线衬线版' if classic else '双色技术版',2000,1060)
    svg=(dest/'Figure3.svg').read_text(encoding='utf-8');tree=ET.parse(dest/'Figure3.drawio');rt=tree.getroot().find('.//root')
    fits=[]
    for o in f.items:
        if o['kind']!='text':continue
        font=o['font'];svg=svg.replace(f'id="{o["id"]}" fill=',f'id="{o["id"]}" fill=')
        svg=re.sub(r'(<text id="'+o['id']+r'"[^>]*font-family=")[^"]+',lambda m:m[1]+font,svg)
        cell=rt.find("mxCell[@id='"+o['id']+"']");cell.set('style',re.sub(r'fontFamily=[^;]+','fontFamily='+font,cell.get('style')))
        file={'Times New Roman':'timesbd.ttf' if o['bold'] else 'times.ttf','Calibri':'calibrib.ttf' if o['bold'] else 'calibri.ttf','Bahnschrift':'bahnschrift.ttf','Segoe UI':'segoeuib.ttf' if o['bold'] else 'segoeui.ttf'}[font]
        fo=ImageFont.truetype('C:/Windows/Fonts/'+file,o['size'])
        for line in o['s'].split('\n'):
            if fo.getlength(line)>o['w']+1:fits.append((o['id'],line,fo.getlength(line),o['w']))
    for cell in rt.findall('mxCell'):
        if cell.get('edge')=='1':
            st=cell.get('style').replace('rounded=0','rounded=1' if classic else 'rounded=0')
            if classic:st=st.replace('endArrow=block','endArrow=open').replace('dashPattern=9 7','dashPattern=3 5')
            cell.set('style',st)
    if classic:
        svg=re.sub(r'(<path d="M0,0 L11,5 L0,10 Z") fill="([^"]+)"',r'<path d="M0,0 L11,5 L0,10" fill="none" stroke="\2" stroke-width="1.7"',svg)
        svg=svg.replace('stroke-dasharray="9 7"','stroke-dasharray="3 5"')
    extra=[]
    for num,(luc,phos,x,y,size,color) in enumerate(icons):
        lib='lucide' if classic else 'phosphor';name=luc if classic else phos
        raw=(assets/(lib+'-'+name+'.svg')).read_text(encoding='utf-8');root=ET.fromstring(raw)
        root.set('width',str(size));root.set('height',str(size));root.set('color',color)
        if classic:root.set('stroke-width','1.45')
        else:root.set('fill',color)
        raw=ET.tostring(root,encoding='unicode').replace('ns0:','').replace(':ns0','').replace('currentColor',color)
        # Native SVG paths remain editable in vector editors; Draw.io retains a replaceable vector icon object.
        inner=raw.replace('<svg ',f'<svg x="{x}" y="{y}" ',1);extra.append(inner)
        c=ET.SubElement(rt,'mxCell',id='icon'+str(num),value='',vertex='1',parent='1',style='shape=image;aspect=fixed;imageAspect=0;image=data:image/svg+xml,'+urllib.parse.quote(raw,safe='')+';')
        ET.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(size),height=str(size),attrib={'as':'geometry'})
    svg=svg.replace('</svg>','\n'.join(extra)+'\n</svg>')
    (dest/'Figure3.svg').write_text(svg,encoding='utf-8');tree.write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
    (dest/'text-fit.json').write_text(json.dumps(fits,indent=2),encoding='utf-8')
    (dest/'design-notes.txt').write_text('Derived from 07-reference-modular. Same scientific mechanism, new typography, lighter boundaries and 11 semantic SVG icons. Icon sources and licenses in ../../icon-assets. Text and shapes editable in drawio; icons are replaceable/resizable vector objects. Full icon paths are editable in the SVG. Preview design; no new quantitative claims.',encoding='utf-8')
    print(mode,'font-fit issues:',fits)



