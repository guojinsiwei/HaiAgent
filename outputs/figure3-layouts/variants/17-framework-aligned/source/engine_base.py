from pathlib import Path
import math, json, html, xml.etree.ElementTree as ET
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent
W, H = 1800, 1400
INK='#263745'; MUTED='#60717C'; BLUE='#527E9E'; GREEN='#397D68'; RED='#B46A5D'; PURPLE='#8065A4'
PB='#F1F6F9'; PG='#EDF5F0'; PR='#FBF0EB'; PP='#F4F0F8'; LINE='#D5E0E6'

class Drawing:
    def __init__(self): self.items=[]; self.current=None; self.groups={}
    def group(self,name):
        self.current=name
        if name is not None:self.groups[name]=True
    def add(self,kind,**data):
        data.update(kind=kind,id='n'+str(len(self.items)+2),group=self.current)
        self.items.append(data); return data['id']
    def rect(self,x,y,w,h,fill='white',stroke=LINE,r=12,sw=2,dash=False):
        return self.add('rect',x=x,y=y,w=w,h=h,fill=fill,stroke=stroke,r=r,sw=sw,dash=dash)
    def ellipse(self,x,y,w,h,fill='white',stroke=BLUE,sw=2):
        return self.add('ellipse',x=x,y=y,w=w,h=h,fill=fill,stroke=stroke,sw=sw)
    def text(self,x,y,w,h,s,size=28,color=INK,bold=False,align='left',serif=False):
        return self.add('text',x=x,y=y,w=w,h=h,s=s,size=size,color=color,bold=bold,align=align,serif=serif)
    def line(self,pts,color=BLUE,sw=3,arrow=True,dash=False,source=None,target=None):
        return self.add('line',pts=pts,color=color,sw=sw,arrow=arrow,dash=dash,source=source,target=target)
    def tag(self,x,y,w,s,fill=PB,color=BLUE,size=25):
        self.rect(x,y,w,42,fill,'none',10);self.text(x+10,y+3,w-20,36,s,size,color,True,'center')
    def heading(self,x,y,n,s,w=380):
        self.ellipse(x,y+3,38,38,BLUE,'none');self.text(x,y+3,38,38,n,24,'white',True,'center')
        self.text(x+52,y,w-52,44,s,30,INK,True)
    def node(self,x,y,label,color=PURPLE,fill='white',d=56):
        i=self.ellipse(x-d/2,y-d/2,d,d,fill,color,2.5)
        self.text(x-d/2,y-d/2,d,d,label,27,color,True,'center');return i
    def screen(self,x,y,w,h,title,color=BLUE):
        i=self.rect(x,y,w,h,'white',color,12,2.5)
        self.rect(x+2,y+2,w-4,45,PB if color==BLUE else PG,'none',10)
        self.text(x+17,y+4,w-60,40,title,26,color,True)
        for k in range(2): self.ellipse(x+w-36+k*12,y+19,6,6,color,'none')
        self.line([(x,y+46),(x+w,y+46)],color,1,False)
        return i
    def export(self):
        defs=[]
        for c in sorted({o['color'] for o in self.items if o['kind']=='line'}):
            defs.append(f'<marker id="a{c[1:]}" markerWidth="12" markerHeight="12" refX="11" refY="5" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L11,5 L0,10 Z" fill="{c}"/></marker>')
        svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">','<title>Figure 3. Semantic exploration and workflow self-evolution</title>','<rect width="100%" height="100%" fill="white"/>','<defs>'+''.join(defs)+'</defs>']
        mx=ET.Element('mxfile',host='app.diagrams.net',type='device')
        page=ET.SubElement(mx,'diagram',name='Figure 3 — B + C',id='figure3')
        model=ET.SubElement(page,'mxGraphModel',grid='1',gridSize='10',page='1',pageScale='1',pageWidth=str(W),pageHeight=str(H),math='0',shadow='0')
        rt=ET.SubElement(model,'root');ET.SubElement(rt,'mxCell',id='0');ET.SubElement(rt,'mxCell',id='1',parent='0')
        groups={}
        for gi,name in enumerate(self.groups):
            objs=[o for o in self.items if o['group']==name and o['kind']!='line']
            if not objs:continue
            x=min(o['x'] for o in objs);y=min(o['y'] for o in objs)
            w=max(o['x']+o['w'] for o in objs)-x;h=max(o['y']+o['h'] for o in objs)-y
            gid='group'+str(gi);groups[name]=(gid,x,y)
            c=ET.SubElement(rt,'mxCell',id=gid,value='',style='group;fillColor=none;strokeColor=none;connectable=0;',vertex='1',connectable='0',parent='1')
            ET.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),attrib={'as':'geometry'})
        byid={o['id']:o for o in self.items}
        for o in self.items:
            k=o['kind'];sid=o['id'];par,gx,gy=groups.get(o['group'],('1',0,0))
            if k=='line':
                p=o['pts'];d=' stroke-dasharray="9 7"' if o['dash'] else ''
                a=f' marker-end="url(#a{o["color"][1:]})"' if o['arrow'] else ''
                svg.append(f'<polyline id="{sid}" points="'+ ' '.join(f'{x},{y}' for x,y in p)+f'" fill="none" stroke="{o["color"]}" stroke-width="{o["sw"]}" stroke-linejoin="round"{d}{a}/>')
                style=f'edgeStyle=none;rounded=0;html=0;strokeColor={o["color"]};strokeWidth={o["sw"]};endArrow={"block" if o["arrow"] else "none"};endSize=9;dashed={int(o["dash"])};dashPattern=9 7;'
                attrs={}
                for role,point,pref in [('source',p[0],'exit'),('target',p[-1],'entry')]:
                    if o.get(role):
                        obj=byid[o[role]];attrs[role]=obj['id'];style+=f'{pref}X={(point[0]-obj["x"])/obj["w"]};{pref}Y={(point[1]-obj["y"])/obj["h"]};{pref}Perimeter=0;'
                cell=ET.SubElement(rt,'mxCell',id=sid,edge='1',parent='1',style=style,**attrs)
                geo=ET.SubElement(cell,'mxGeometry',relative='1',attrib={'as':'geometry'})
                for label,pt in [('sourcePoint',p[0]),('targetPoint',p[-1])]:ET.SubElement(geo,'mxPoint',x=str(pt[0]),y=str(pt[1]),attrib={'as':label})
                if len(p)>2:
                    ar=ET.SubElement(geo,'Array',attrib={'as':'points'})
                    for xx,yy in p[1:-1]:ET.SubElement(ar,'mxPoint',x=str(xx),y=str(yy))
                continue
            x,y,w,h=[o[t] for t in ('x','y','w','h')]
            if k=='text':
                font='Georgia' if o['serif'] else 'Arial';size=o['size'];lines=o['s'].split('\n');lh=size*1.22
                top=y+(h-len(lines)*lh)/2;anchor={'left':'start','center':'middle','right':'end'}[o['align']]
                tx=x if anchor=='start' else x+w if anchor=='end' else x+w/2
                svg.append(f'<text id="{sid}" fill="{o["color"]}" font-family="{font}" font-size="{size}" font-weight="{700 if o["bold"] else 400}" text-anchor="{anchor}">')
                for j,s in enumerate(lines):svg.append(f'<tspan x="{tx}" y="{top+size+j*lh}">{html.escape(s)}</tspan>')
                svg.append('</text>')
                style=f'text;html=0;strokeColor=none;fillColor=none;align={o["align"]};verticalAlign=middle;whiteSpace=wrap;spacing=0;fontFamily={font};fontSize={size};fontColor={o["color"]};fontStyle={int(o["bold"])};'
                cell=ET.SubElement(rt,'mxCell',id=sid,parent=par,vertex='1',value=o['s'],style=style)
            else:
                d=' stroke-dasharray="9 7"' if o.get('dash') else ''
                at=f'id="{sid}" fill="{o["fill"]}" stroke="{o["stroke"]}" stroke-width="{o["sw"]}"{d}'
                if k=='rect':svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{o["r"]}" {at}/>')
                else:svg.append(f'<ellipse cx="{x+w/2}" cy="{y+h/2}" rx="{w/2}" ry="{h/2}" {at}/>')
                style=f'shape={"rectangle" if k=="rect" else "ellipse"};rounded={int(k=="rect" and o.get("r",0)>0)};absoluteArcSize=1;arcSize={o.get("r",0)*2};html=0;fillColor={o["fill"]};strokeColor={o["stroke"]};strokeWidth={o["sw"]};dashed={int(o.get("dash",False))};'
                cell=ET.SubElement(rt,'mxCell',id=sid,parent=par,vertex='1',style=style)
            ET.SubElement(cell,'mxGeometry',x=str(x-gx),y=str(y-gy),width=str(w),height=str(h),attrib={'as':'geometry'})
        # Preserve authored stacking at the root while keeping each vignette grouped.
        rootcells={c.get('id'):c for c in rt.findall('mxCell')}
        order=['0','1'];seen=set(order)
        for o in self.items:
            key=groups[o['group']][0] if o['kind']!='line' and o['group'] in groups else o['id']
            if key not in seen:order.append(key);seen.add(key)
        rt[:]=[rootcells[key] for key in order]+[c for key,c in rootcells.items() if key not in seen]
        svg.append('</svg>');(ROOT/'Figure3.svg').write_text('\n'.join(svg),encoding='utf-8')
        ET.indent(mx);ET.ElementTree(mx).write(ROOT/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
        (ROOT/'geometry.json').write_text(json.dumps(self.items,indent=2),encoding='utf-8')
        issues=[]
        for o in self.items:
            if o['kind']!='text':continue
            fontfile='georgiab.ttf' if o['serif'] and o['bold'] else 'georgia.ttf' if o['serif'] else 'arialbd.ttf' if o['bold'] else 'arial.ttf'
            font=ImageFont.truetype('C:/Windows/Fonts/'+fontfile,o['size'])
            for s in o['s'].split('\n'):
                if font.getlength(s)>o['w']+1:issues.append({'id':o['id'],'text':s,'width':font.getlength(s),'available':o['w']})
            if len(o['s'].split('\n'))*o['size']*1.22>o['h']+2:issues.append({'id':o['id'],'height_overflow':o['s']})
        (ROOT/'text-fit.json').write_text(json.dumps(issues,indent=2),encoding='utf-8')
        print(json.dumps({'objects':len(self.items),'editable_groups':len(groups),'text_fit_issues':len(issues)}))
