from pathlib import Path
import xml.etree.ElementTree as ET
import html, json, math, textwrap, zipfile
from PIL import ImageFont

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'editable'; OUT.mkdir(exist_ok=True)
INK='#233444'; MUTED='#5E6E7A'; BLUE='#547FA8'; GREEN='#538673'; ORANGE='#CB9563'; PURPLE='#8A75A5'
PALEBLUE='#EDF4FA'; PALEGREEN='#EFF6F1'; PALEORANGE='#FCF1E7'; PALEPURPLE='#F3EFF8'
FONT=Path('C:/Windows/Fonts/arial.ttf')
BOLD=Path('C:/Windows/Fonts/arialbd.ttf')
class Fig:
    def __init__(self,num,title,subtitle,ref):
        self.num=num; self.title=title; self.ref=ref; self.items=[]; self.notes=[]
        self.text(44,23,1512,42,title,32,bold=True,serif=True)
        self.text(46,73,1508,32,subtitle,20,color=MUTED)
        self.line([(44,117),(1556,117)],'#D8E1E8',1,arrow=False)
    def add(self,kind,**kw):
        kw.update(kind=kind,id=f'f{self.num}-n'+str(len(self.items)+2)); self.items.append(kw); return kw['id']
    def rect(self,x,y,w,h,fill='white',stroke=INK,r=14,dash=False,sw=1.7):
        return self.add('rect',x=x,y=y,w=w,h=h,fill=fill,stroke=stroke,r=r,dash=dash,sw=sw)
    def ellipse(self,x,y,w,h,fill,stroke=INK,sw=1.7):
        return self.add('ellipse',x=x,y=y,w=w,h=h,fill=fill,stroke=stroke,sw=sw)
    def diamond(self,x,y,w,h,fill,stroke=INK):
        return self.add('diamond',x=x,y=y,w=w,h=h,fill=fill,stroke=stroke,sw=1.8)
    def text(self,x,y,w,h,s,size=21,color=INK,bold=False,align='left',serif=False):
        return self.add('text',x=x,y=y,w=w,h=h,s=s,size=size,color=color,bold=bold,align=align,serif=serif)
    def line(self,pts,color=INK,sw=2.4,dash=False,arrow=True):
        return self.add('line',pts=pts,color=color,sw=sw,dash=dash,arrow=arrow)
    def panel(self,x,y,w,h,title,fill,accent):
        if self.num in (1,3,10):
            self.rect(x,y,w,h,fill,accent if self.num==3 else 'none',22,sw=1)
            self.text(x+18,y+10,w-36,36,title,25,bold=True,color=accent,serif=True)
            self.line([(x+18,y+56),(x+w-18,y+56)],accent,1,arrow=False)
        elif self.num in (4,8):
            self.rect(x,y,w,h,'white',accent,16,dash=self.num==8)
            self.text(x+18,y+10,w-36,36,title,25,bold=True,color=accent,serif=True)
            self.rect(x+18,y+58,54,5,accent,'none',1)
        elif self.num==5:
            self.rect(x,y,w,h,fill,accent,12,dash=True,sw=1.2)
            self.text(x+18,y+10,w-36,36,title,25,bold=True,color=accent,serif=True)
        else:
            self.rect(x,y,w,h,fill,'none',22)
            self.rect(x,y,w,54,accent,'none',15)
            self.text(x+18,y+10,w-36,36,title,25,bold=True,color='white',serif=True)
    def box(self,x,y,w,h,title,body='',fill='white',stroke=BLUE,sz=23):
        self.rect(x,y,w,h,fill,stroke)
        if body:
            self.text(x+14,y+7,w-28,32,title,sz,bold=True,align='center')
            self.text(x+13,y+43,w-26,h-47,body,19,align='center')
        else: self.text(x+10,y+8,w-20,h-16,title,sz,bold=True,align='center')
    def tag(self,x,y,w,s,fill=PALEBLUE,color=BLUE):
        self.rect(x,y,w,32,fill,'none',8); self.text(x+7,y+3,w-14,26,s,17,color,bold=True,align='center')
    def screen(self,x,y,w=180,h=120,label='GUI observation'):
        self.rect(x,y,w,h,'white',BLUE,8)
        self.rect(x+1,y+1,w-2,20,BLUE,'none',6)
        for i in range(3): self.ellipse(x+10+i*13,y+7,6,6,'white','none')
        self.rect(x+12,y+32,w*.24,h-46,PALEBLUE,'none',3)
        self.rect(x+w*.32,y+32,w*.59,15,'#DDE8F0','none',3)
        self.rect(x+w*.32,y+57,w*.42,12,'#E9EDF0','none',3)
        self.rect(x+w*.32,y+h-32,w*.25,19,PALEGREEN,GREEN,3)
        self.text(x,y+h+7,w,24,label,17,align='center',color=MUTED)
    def graph(self,x,y,w=230,h=150,color=PURPLE,variant=0):
        # Illustrative role-graph glyph: every node/edge remains native.
        d=34 if h<=125 else 44; c=d/2
        pos=[(x,y+h*.30),(x+w*.40,y),(x+w*.78,y+h*.30),(x+w*.40,y+h*.68)]
        for a,b in [(0,1),(1,2),(2,3),(3,0)]+([(1,3)] if variant else []):
            ax,ay=pos[a]; bx,by=pos[b]
            vx=bx-ax; vy=by-ay; length=math.hypot(vx,vy)
            self.line([(ax+c+c*vx/length,ay+c+c*vy/length),(bx+c-c*vx/length,by+c-c*vy/length)],color,2,arrow=False)
        for (px,py),label in zip(pos,['C','P','S','M']):
            self.ellipse(px,py,d,d,'white',color,2)
            self.text(px,py+2,d,d-4,label,18 if d==34 else 20,color,bold=True,align='center')
        self.ellipse(x+w*.78,y+h*.68,d,d,PALEORANGE,ORANGE)
        self.text(x+w*.78,y+h*.68+2,d,d-4,'K',18 if d==34 else 20,ORANGE,True,'center')
        self.line([(x+w*.78+c,y+h*.30+d),(x+w*.78+c,y+h*.68)],ORANGE,2)
        if variant==2:
            self.line([(x+w*.78,y+h*.68+c),(x+w*.40+d,y+h*.68+c)],ORANGE,2,True)
    def footer(self,s='Solid arrows: interaction flow     Dashed arrows: training-time transfer     Language model weights remain fixed'):
        self.text(46,848,1508,35,s,17,color=MUTED)
    def export(self):
        svg=['<svg xmlns="http://www.w3.org/2000/svg" width="2200" height="1200" viewBox="0 0 2200 1200">',
             '<rect width="2200" height="1200" fill="white"/>','<defs>']
        colors={o['color'] for o in self.items if o['kind']=='line'}
        for c in colors:
            svg.append(f'<marker id="a{c[1:]}" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L8,4 L0,8 Z" fill="{c}"/></marker>')
        svg.append('</defs>')
        mx=ET.Element('mxfile',host='app.diagrams.net',type='device')
        page=ET.SubElement(mx,'diagram',id=f'sage-{self.num}',name=f'{self.num:02d} {self.title}')
        model=ET.SubElement(page,'mxGraphModel',dx='2200',dy='1200',grid='1',gridSize='10',page='1',pageScale='1',pageWidth='2200',pageHeight='1200',math='0',shadow='0')
        rt=ET.SubElement(model,'root'); rid=f'f{self.num}-0'; lid=f'f{self.num}-1'
        ET.SubElement(rt,'mxCell',id=rid); ET.SubElement(rt,'mxCell',id=lid,parent=rid)
        def terminal(p):
            candidates=[]
            for a in self.items:
                if a['kind'] not in ['rect','ellipse','diamond']: continue
                if a.get('stroke')=='none' or (a['h']>220 and a['w']>300): continue
                xx,yy,ww,hh=[a[z] for z in ['x','y','w','h']]
                if xx-1<=p[0]<=xx+ww+1 and yy-1<=p[1]<=yy+hh+1:
                    edge=min(abs(p[0]-xx),abs(p[0]-xx-ww),abs(p[1]-yy),abs(p[1]-yy-hh))
                    if edge<2 or a['kind']=='ellipse': candidates.append(a)
            return min(candidates,key=lambda a:a['w']*a['h']) if candidates else None
        for o in self.items:
            k=o['kind']; sid=o['id']
            if k=='line':
                p=o['pts']; dash=' stroke-dasharray="7 5"' if o['dash'] else ''
                end=f' marker-end="url(#a{o["color"][1:]})"' if o['arrow'] else ''
                svg.append(f'<polyline id="{sid}" points="'+ ' '.join(f'{x},{y}' for x,y in p)+f'" fill="none" stroke="{o["color"]}" stroke-width="{o["sw"]}" stroke-linejoin="round"{dash}{end}/>')
                style=f'edgeStyle=none;rounded=0;html=0;strokeColor={o["color"]};strokeWidth={o["sw"]};endArrow={"block" if o["arrow"] else "none"};endSize=7;dashed={int(o["dash"])};'
                attrs={}
                for role,point,prefix in [('source',p[0],'exit'),('target',p[-1],'entry')]:
                    a=terminal(point)
                    if a:
                        attrs[role]=a['id']
                        style+=f'{prefix}X={(point[0]-a["x"])/a["w"]};{prefix}Y={(point[1]-a["y"])/a["h"]};{prefix}Perimeter=0;'
                cell=ET.SubElement(rt,'mxCell',id=sid,style=style,edge='1',parent=lid,**attrs)
                g=ET.SubElement(cell,'mxGeometry',relative='1',attrib={'as':'geometry'})
                ET.SubElement(g,'mxPoint',x=str(p[0][0]),y=str(p[0][1]),attrib={'as':'sourcePoint'})
                ET.SubElement(g,'mxPoint',x=str(p[-1][0]),y=str(p[-1][1]),attrib={'as':'targetPoint'})
                if len(p)>2:
                    ar=ET.SubElement(g,'Array',attrib={'as':'points'})
                    for x,y in p[1:-1]: ET.SubElement(ar,'mxPoint',x=str(x),y=str(y))
                continue
            x,y,w,h=(o[t] for t in ('x','y','w','h'))
            if k=='text':
                fs=o['size']; font='Comic Sans MS' if o['serif'] else 'Times New Roman'
                lines=o['s'].split('\n'); lh=fs*1.24
                top=y+(h-len(lines)*lh)/2
                anchor={'left':'start','center':'middle','right':'end'}[o['align']]
                tx=x if anchor=='start' else x+w/2 if anchor=='middle' else x+w
                svg.append(f'<text id="{sid}" fill="{o["color"]}" font-family="{font},sans-serif" font-size="{fs}" font-weight="{700 if o["bold"] else 400}" text-anchor="{anchor}">')
                for j,s in enumerate(lines): svg.append(f'<tspan x="{tx}" y="{top+fs+j*lh}">{html.escape(s)}</tspan>')
                svg.append('</text>')
                style=f'text;html=0;strokeColor=none;fillColor=none;align={o["align"]};verticalAlign=middle;whiteSpace=wrap;rounded=0;spacing=0;fontFamily={font};fontSize={fs};fontColor={o["color"]};fontStyle={1 if o["bold"] else 0};'
                cell=ET.SubElement(rt,'mxCell',id=sid,value=o['s'],style=style,vertex='1',parent=lid)
            else:
                fill=o['fill']; stroke=o['stroke']; sw=o['sw']; dash=' stroke-dasharray="7 5"' if o.get('dash') else ''
                att=f'id="{sid}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash}'
                if k=='rect': svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{o["r"]}" {att}/>')
                elif k=='ellipse': svg.append(f'<ellipse cx="{x+w/2}" cy="{y+h/2}" rx="{w/2}" ry="{h/2}" {att}/>')
                else: svg.append(f'<polygon points="{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}" {att}/>')
                shape={'rect':'rectangle','ellipse':'ellipse','diamond':'rhombus'}[k]
                style=f'shape={shape};rounded={int(k=="rect" and o.get("r",0)>0)};arcSize=12;html=0;fillColor={fill};strokeColor={stroke};strokeWidth={sw};dashed={int(o.get("dash",False))};'
                cell=ET.SubElement(rt,'mxCell',id=sid,style=style,vertex='1',parent=lid)
            ET.SubElement(cell,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),attrib={'as':'geometry'})
        svg.append('</svg>')
        name=f'{self.num:02d}-SAGE'
        (OUT/(name+'.svg')).write_text('\n'.join(svg),encoding='utf-8')
        ET.indent(mx); ET.ElementTree(mx).write(OUT/(name+'.drawio'),encoding='utf-8',xml_declaration=True)
        (ROOT/'geometry').mkdir(exist_ok=True)
        (ROOT/'geometry'/(name+'.json')).write_text(json.dumps(self.items,ensure_ascii=False,indent=2),encoding='utf-8')
        return page




