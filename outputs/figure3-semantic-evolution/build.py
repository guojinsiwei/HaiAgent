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

f=Drawing()
f.rect(30,22,1740,798,PB,'none',24)
f.rect(30,862,1740,452,PP,'none',24)
f.text(62,45,1150,55,'(a)  Evidence-guided semantic exploration',38,bold=True,serif=True)
f.tag(1298,51,427,'One workflow version per task','white',BLUE,25)
f.text(80,117,1450,42,'Example goal: find the email of the lowest-rated review’s author.',29)

# Each vignette is an editable native group.
f.group('semantic-state')
f.heading(80,185,'1','Semantic state',350)
state=f.screen(80,250,330,185,'Customers')
f.text(98,304,165,36,'Name',25,MUTED,True);f.text(252,304,140,36,'Identity',25,MUTED,True)
for yy in [347,391]:
    f.rect(94,yy-1,301,37,PB,'none',3)
    f.text(107,yy,128,34,'Emma',26);f.text(260,yy,115,34,'?',28,BLUE,True,'center')
f.text(80,465,330,37,'Known',27,BLUE,True)
f.text(80,507,350,36,'Two names match.',28)
f.text(80,555,330,35,'Unknown: review author',27,RED)

f.group('route-hypothesis')
f.heading(475,185,'2','Route hypothesis',395)
route=f.rect(475,250,392,340,'white',BLUE,16,2.5)
f.tag(494,268,66,'H₀',PB,BLUE,28)
f.text(578,268,267,42,'Customer profile',28,BLUE,True)
f.text(497,329,345,35,'Expected evidence',27,MUTED,True)
f.text(497,371,345,68,'A direct link between\nauthor and email',28)
f.line([(497,455),(842,455)],LINE,1,False)
f.text(497,473,345,35,'Abandon when',27,RED,True)
f.text(497,515,345,65,'Only inline editing;\nidentity still unresolved',27)

f.group('execution-feedback')
f.heading(930,185,'3','Execute & observe',380)
feedback=f.screen(930,250,350,185,'Click a name')
f.text(951,306,105,35,'Emma',27)
f.rect(1070,303,187,43,'white',BLUE,5)
f.text(1084,308,159,33,'Inline editor',25,BLUE)
f.rect(948,368,310,47,PR,'none',8)
f.text(959,375,288,33,'Author link still missing',25,RED,True)
f.tag(930,464,138,'Stalled',PR,RED,27)
f.text(930,518,355,70,'Observed result fails\nthe route’s expectation.',27)

f.group('route-revision')
f.heading(1360,185,'4','Revise the route',360)
revised=f.rect(1360,250,350,185,PG,GREEN,16,2.5)
f.tag(1378,266,65,'H₁','white',GREEN,28)
f.text(1455,265,235,42,'Review detail',29,GREEN,True)
f.text(1380,320,310,37,'Check the source record',26,GREEN)
f.line([(1381,370),(1689,370)],'#C5DCCE',1,False)
f.text(1381,383,310,35,'Product · rating · author',26)
observed=f.rect(1359,488,352,122,'none','none',0)
f.line([(1515,435),(1515,482)],GREEN,2.8,source=revised,target=observed)
f.text(1532,443,176,34,'execute',25,GREEN)
f.text(1360,492,350,37,'Observed evidence',27,GREEN,True)
f.text(1360,539,350,66,'Review links the author\nto the visible email.',27)

f.group(None)
f.line([(410,365),(475,365)],BLUE,3.3,source=state,target=route)
f.line([(867,365),(930,365)],BLUE,3.3,source=route,target=feedback)
f.line([(1280,365),(1360,365)],GREEN,3.3,source=feedback,target=revised)
f.text(1283,306,73,48,'revise',23,GREEN,True,'center')

f.group('task-local-experience')
memory=f.rect(475,650,805,104,'#FFFCF1','#D8C899',14,2)
f.text(495,663,350,36,'Task-local experience',28,'#806B36',True)
f.text(850,663,410,35,'Reset for each new task',25,MUTED,False,'right')
f.text(495,709,760,35,'Condition · lesson · exception · source steps',27)
f.group(None)
f.line([(1107,590),(1107,650)],'#AD965C',2.8,source=feedback,target=memory)
f.line([(475,700),(448,700),(448,548),(475,548)],'#AD965C',2.8,target=route,source=memory)
f.text(740,608,335,34,'Executed interactions',25,'#806B36',align='right')
f.line([(1711,570),(1735,570),(1735,789),(246,789),(246,604)],BLUE,2.8,source=observed)
f.rect(82,681,338,66,PB,'none',0)
f.text(82,681,338,66,'Continue with\nupdated evidence',27,BLUE)
f.text(1370,642,335,36,'Feedback states',25,MUTED,True,'center')
f.text(1370,680,335,68,'Progress / Stalled /\nUncertain',26,MUTED,False,'center')

# Inter-task workflow update: a separate timescale, with no current-task mutation.
f.text(62,880,1320,55,'(b)  Workflow self-evolution across training tasks',38,bold=True,serif=True)
f.tag(1430,886,295,'Frozen model weights','white',PURPLE,24)
f.group('training-traces')
f.text(82,957,255,43,'Training traces',29,PURPLE,True)
for dx,dy in [(16,-12),(8,-6),(0,0)]:
    trace=f.rect(105+dx,1025+dy,115,105,'white',PURPLE,7,2)
for j in range(3):f.line([(124,1047+j*24),(202,1047+j*24)],PURPLE,2,False)
f.text(82,1151,255,75,'Actions and\nobservations',27)

f.group('graph-proposal')
f.text(389,957,360,43,'Propose a role graph',29,PURPLE,True)
f.text(390,1007,130,34,'Current Gₖ',25,MUTED)
old=f.node(440,1093,'S',BLUE,PB)
f.line([(481,1093),(548,1093)],PURPLE,2.5)
f.text(557,1007,224,34,'Candidate G′',25,PURPLE)
p=f.node(591,1068,'P',PURPLE,PP);s=f.node(727,1068,'S',BLUE,PB);m=f.node(660,1162,'M',PURPLE,PP)
f.line([(619,1068),(699,1068)],PURPLE,2.5,source=p,target=s)
f.line([(711,1090),(676,1140)],PURPLE,2.5,source=s,target=m)
f.line([(642,1140),(608,1090)],PURPLE,2.5,source=m,target=p)
f.text(384,1220,402,35,'Illustrative topology update',25,MUTED,False,'center')

f.group('paired-fragment-check')
f.text(841,957,450,43,'Paired fragment check',29,PURPLE,True)
inp=f.rect(850,1019,432,45,'white',PURPLE,8)
f.text(862,1024,408,35,'Same frozen real input',27,PURPLE,True,'center')
parent=f.rect(850,1091,190,61,'white',BLUE,8)
cand=f.rect(1092,1091,190,61,'white',PURPLE,8)
f.text(856,1099,178,43,'Parent',27,BLUE,True,'center');f.text(1098,1099,178,43,'Candidate',27,PURPLE,True,'center')
f.line([(965,1064),(965,1091)],PURPLE,2,source=inp,target=parent)
f.line([(1174,1064),(1174,1091)],PURPLE,2,source=inp,target=cand)
f.text(844,1170,448,70,'Stop at the next action request\nLocal executability · zero GUI',26,MUTED,False,'center')

f.group('next-workflow')
f.text(1384,957,335,43,'Select next version',29,PURPLE,True)
nextversion=f.rect(1390,1020,327,104,'white',PURPLE,12,2.5)
f.text(1405,1030,297,84,'Adopt candidate\nor retain parent',28,PURPLE,True,'center')
later=f.rect(1390,1170,327,68,PG,GREEN,12,2.5)
f.text(1402,1183,303,42,'Run later training tasks',26,GREEN,True,'center')
f.line([(1553,1124),(1553,1170)],PURPLE,3,source=nextversion,target=later)
f.group(None)
f.line([(280,1090),(370,1090)],PURPLE,3)
f.line([(781,1090),(829,1090)],PURPLE,3)
f.line([(1297,1090),(1382,1090)],PURPLE,3)
f.line([(1553,1238),(1553,1287),(246,1287),(246,1133)],PURPLE,2.8,dash=True,source=later)
f.rect(608,1268,681,37,PP,'none',0)
f.text(608,1268,681,37,'New training trajectories feed the next update',26,PURPLE,False,'center')

# Cross-panel trace transfer and next-task binding stay in the outer gutters.
f.line([(1265,590),(1310,590),(1310,781)],PURPLE,2.5,arrow=False,dash=True)
f.line([(1310,798),(1310,841),(49,841),(49,1034),(91,1034)],PURPLE,2.5,dash=True)
f.rect(80,823,595,36,'white','none',0)
f.text(80,823,595,36,'Completed training trajectories',26,PURPLE)
f.line([(1717,1204),(1786,1204),(1786,130),(1723,130)],PURPLE,2.8,dash=True,source=later)
f.tag(1298,109,427,'Bind version at the next task','white',PURPLE,25)

f.text(54,1330,1692,32,'S: Solver   ·   P: Planner   ·   M: Monitor   ·   Schematic GUI example and illustrative graph edit',24,MUTED,align='center')
f.text(54,1366,1692,31,'Blue: task interaction   ·   Gold: local experience   ·   Purple: workflow update   ·   Dashed: transfer between tasks',24,MUTED,align='center')
f.export()

caption='Figure 3. Evidence-guided semantic exploration and workflow self-evolution. (a) A schematic GUI example illustrates how a route hypothesis specifies expected evidence and an abandonment condition. Observed interaction outcomes guide route revision, while conditional lessons from executed interactions support subsequent decisions within the same task. (b) Completed training traces inform role-graph proposals. The parent and candidate are checked on the same frozen real decision input, stopping at the next action request without executing GUI actions. The candidate may be adopted or the parent retained; the selected workflow is bound to later tasks. The graph edit is illustrative. Task-local experience resets between tasks and model weights remain fixed.'
(ROOT/'Figure3-caption.txt').write_text(caption+'\n\n图3：交互证据驱动的语义探索与工作流自进化。上半部通过界面示意展开路线假设、预期证据、停滞反馈与路线修订，并展示任务内条件经验的使用。下半部展示训练轨迹生成角色图候选、相同冻结真实输入上的父图/候选局部可执行检查、版本选择及后续任务绑定。界面与角色拓扑为机制示意。\n',encoding='utf-8')
(ROOT/'design-notes.txt').write_text('Purpose: Figure 3 expands B (semantic exploration) and C (workflow self-evolution); no baseline comparison.\nRenderer: native SVG and native mxGraph/Draw.io primitives from build.py. All text, shapes and connectors are editable; composite vignettes are grouped.\nSource: ../yz-five-overviews/inputs/METHOD.txt; ../../projects/ZH/additive/{agent,memory,evolution,fragments}.py. Example narrative: historical WebArena 244 in ../../projects/kam-yz-engineering-rerun-20261029/SEMANTIC_MECHANISM_AUDIT_20261030.txt. UI vignettes are schematic, not screenshots. The graph edit is illustrative, not attributed to that task.\nScope: task-local experience only; graph changes at subsequent task boundaries; frozen base model; same-input local next-action checks perform zero GUI.\nTarget: double-column/full-width paper figure. Preview uses 1800 x 1400 source geometry; 24–38 px type. Small labels use 24–26 px as a soft typography adaptation; assess the preview at actual publication width.\nNo workspace contract resolved for this local output. No manuscript or experimental files changed.\n',encoding='utf-8')
