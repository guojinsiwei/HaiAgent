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
            self.line([(ax+c,ay+c),(bx+c,by+c)],color,2,arrow=False)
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
        svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900">',
             '<rect width="1600" height="900" fill="white"/>','<defs>']
        colors={o['color'] for o in self.items if o['kind']=='line'}
        for c in colors:
            svg.append(f'<marker id="a{c[1:]}" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L8,4 L0,8 Z" fill="{c}"/></marker>')
        svg.append('</defs>')
        mx=ET.Element('mxfile',host='app.diagrams.net',type='device')
        page=ET.SubElement(mx,'diagram',id=f'sage-{self.num}',name=f'{self.num:02d} {self.title}')
        model=ET.SubElement(page,'mxGraphModel',dx='1600',dy='900',grid='1',gridSize='10',page='1',pageScale='1',pageWidth='1600',pageHeight='900',math='0',shadow='0')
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
                fs=o['size']; font='Georgia' if o['serif'] else 'Arial'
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

def fig01():
    f=Fig(1,'SAGE | From visual evidence to adaptive reasoning','A three-part overview of semantic exploration and training-time workflow evolution',1)
    f.panel(40,145,470,660,'(a) Observe & abstract',PALEBLUE,BLUE)
    f.panel(534,145,490,660,'(b) Explore with evidence',PALEGREEN,GREEN)
    f.panel(1048,145,512,660,'(c) Evolve the workflow',PALEPURPLE,PURPLE)
    f.tag(70,220,190,'Task goal',PALEORANGE,ORANGE)
    f.screen(85,285,170,120,'GUI (schematic)')
    f.box(290,292,185,105,'Converter','Visual evidence\n→ semantics',stroke=BLUE,sz=22)
    f.line([(255,345),(290,345)],BLUE)
    f.line([(165,252),(165,268),(382,268),(382,292)],BLUE)
    f.line([(382,397),(382,455)],BLUE)
    f.box(76,455,400,150,'Task-relevant semantic state','Current state  •  Unknowns\nObserved transitions\nChronological interaction segments',PALEBLUE,BLUE)
    f.line([(475,525),(555,525),(555,260),(590,260)],GREEN)
    f.box(590,218,370,94,'Planner','Compare route hypotheses',stroke=GREEN)
    f.box(590,350,170,140,'Route A','Current\nmechanism',stroke=GREEN,sz=21)
    f.box(790,350,170,140,'Route B','Alternative\nmechanism',stroke=GREEN,sz=21)
    f.line([(775,312),(775,330),(675,330),(675,350)],GREEN)
    f.line([(775,330),(875,330),(875,350)],GREEN)
    f.line([(675,490),(675,525),(680,525),(680,553)],GREEN)
    f.line([(875,490),(875,525),(680,525)],GREEN,arrow=False)
    f.box(590,553,155,83,'Solver / Critic','GUI action',stroke=GREEN,sz=18)
    f.box(805,553,155,83,'Monitor','Progress',stroke=GREEN,sz=21)
    f.line([(745,595),(805,595)],GREEN)
    f.box(590,694,370,73,'Task-local experience','Conditions • exceptions • evidence',PALEGREEN,GREEN,21)
    f.line([(880,636),(880,694)],GREEN)
    f.line([(590,730),(565,730),(565,290),(590,290)],GREEN)
    f.box(76,674,400,93,'GUI environment','New screenshot + execution feedback',stroke=BLUE)
    f.line([(590,595),(520,595),(520,647),(278,647),(278,674)],BLUE)
    f.line([(76,715),(58,715),(58,343),(85,343)],BLUE)
    f.graph(1162,230,260,140,PURPLE,2)
    f.text(1090,404,425,28,'Role graph + conditional activation',21,align='center')
    f.line([(1305,436),(1305,470)],PURPLE,dash=True)
    f.box(1090,470,425,80,'Completed training trajectories','Generate candidate workflow updates',stroke=PURPLE,sz=22)
    f.line([(1305,550),(1305,578)],PURPLE,dash=True)
    f.box(1090,578,425,80,'Matched-context checks','Schema checks + local executability',stroke=PURPLE,sz=22)
    f.line([(1305,658),(1305,686)],PURPLE,dash=True)
    f.box(1090,686,425,80,'Adopt for subsequent tasks','Retain the parent if checks fail',PALEPURPLE,PURPLE,22)
    f.footer('Graph roles: C = Converter, P = Planner, S = Solver, M = Monitor, K = Critic. Graph structure is schematic; model weights remain fixed.')
    return f

def fig02():
    f=Fig(2,'SAGE | Two directions of adaptation','Within-task execution moves forward; completed training trajectories reshape the reasoning workflow',3)
    f.rect(40,155,1520,660,'#FAF8F5','none',24)
    f.box(65,235,225,350,'Task interface','Goal\n\nVisual observation\n\nExecuted feedback',PALEBLUE,BLUE)
    f.screen(100,628,155,105,'GUI (schematic)')
    f.text(340,170,1100,40,'FORWARD  /  Semantic exploration',25,GREEN,True)
    for x,t,b in [(335,'Converter','Describe state\nand transitions'),(630,'Planner','Form a route\nwith testable signals'),(925,'Solver + Critic','Execute; inspect\ncompletion evidence')]:
        f.box(x,255,245,125,t,b,'white',GREEN,23)
    for x in [580,875]: f.line([(x,315),(x+50,315)],GREEN,3)
    f.line([(290,315),(335,315)],BLUE,3)
    f.box(1245,245,270,225,'Interaction record','Screenshots\nActions\nRoute assessments\nObserved outcomes',PALEGREEN,GREEN)
    f.line([(1170,315),(1245,315)],GREEN,3)
    f.box(630,420,245,100,'Monitor','Update task-local\nprogress evidence',PALEORANGE,ORANGE)
    f.line([(1245,415),(1195,415),(1195,468),(875,468)],ORANGE)
    f.line([(750,420),(750,380)],ORANGE)
    f.line([(630,469),(455,469),(455,380)],ORANGE)
    f.text(340,550,880,40,'BACKWARD  /  Workflow evolution during training',25,PURPLE,True)
    for x,t,b in [(335,'Adopt or retain','Use the checked graph\non subsequent tasks'),(630,'Local trial','Parent and candidate\non the same real context'),(925,'Propose updates','Edit roles, edges\nand activation conditions')]:
        f.box(x,625,245,125,t,b,'white',PURPLE,22)
    f.line([(1245,470),(1210,470),(1210,685),(1170,685)],PURPLE,3,True)
    f.line([(925,685),(875,685)],PURPLE,3,True)
    f.line([(630,685),(580,685)],PURPLE,3,True)
    f.line([(455,625),(455,605),(310,605),(310,225),(750,225),(750,255)],PURPLE,2.4,True)
    f.tag(1245,605,270,'Fixed language model',PALEBLUE,BLUE)
    f.tag(1245,659,270,'Frozen graph for testing',PALEPURPLE,PURPLE)
    f.footer('Orange feedback stays within the task. Purple dashed arrows update the workflow only during the training stage.')
    return f

def fig03():
    f=Fig(3,'SAGE | A conditional graph of reasoning roles','The graph coordinates semantic conversion, route planning, action generation and evidence-based inspection',4)
    f.panel(40,150,380,290,'Visual grounding',PALEBLUE,BLUE)
    f.screen(65,225,125,88,'Schematic')
    f.text(213,222,184,125,'Visible state\nTransitions\nUnknowns',21)
    f.text(68,370,324,45,'Converter preserves evidence',20,BLUE,True,'center')
    f.panel(1180,150,380,290,'Route representation',PALEGREEN,GREEN)
    f.text(1206,218,330,190,'Hypothesis + mechanism\nTarget + ordered steps\nExpected progress signal\nAbandonment condition',21)
    f.panel(40,496,380,300,'Task-local evidence',PALEORANGE,ORANGE)
    f.text(66,566,330,170,'Finding or blocker\nApplicability conditions\nExceptions / next steps\nSupporting interaction IDs',21)
    f.panel(1180,496,380,300,'Training-time evolution',PALEPURPLE,PURPLE)
    f.text(1205,564,330,180,'Completed trajectories\n→ Candidate role graphs\n→ Matched-context trial\n→ Adopt or retain parent',21)
    f.rect(460,163,680,630,'#F8FAFC','#C8D5E0',30)
    f.tag(647,184,305,'ACTIVE WORKFLOW',PALEPURPLE,PURPLE)
    nodes=[(498,286,190,80,'Converter',BLUE),(857,286,225,80,'Planner',GREEN),(878,493,190,80,'Solver',BLUE),(665,675,225,80,'Monitor',ORANGE),(506,493,190,80,'Critic',PURPLE)]
    for x,y,w,h,t,c in nodes: f.box(x,y,w,h,t,stroke=c)
    f.line([(688,325),(857,325)],BLUE,3)
    f.line([(970,366),(970,493)],GREEN,3)
    f.line([(878,533),(696,533)],PURPLE,3)
    f.text(714,490,152,32,'Action / answer',18,align='center')
    f.line([(601,573),(601,714),(665,714)],ORANGE,3)
    f.line([(890,714),(1107,714),(1107,262),(970,262),(970,286)],ORANGE,3)
    f.text(974,607,123,55,'Progress\nfeedback',18,align='center')
    f.box(734,413,135,63,'GUI',fill=PALEBLUE,stroke=BLUE)
    f.line([(973,493),(973,444),(869,444)],BLUE)
    f.line([(734,444),(600,444),(600,366)],BLUE)
    f.line([(597,493),(597,400),(905,400),(905,366)],PURPLE,2.3,True)
    f.text(660,373,225,26,'Inspect / recover',18,PURPLE,align='center')
    f.line([(420,325),(498,325)],BLUE,2,True)
    f.line([(1180,325),(1082,325)],GREEN,2,True)
    f.line([(420,714),(665,714)],ORANGE,2,True)
    f.line([(1180,754),(1140,754)],PURPLE,2,True)
    f.footer('Role-graph illustration. Conditional branches request additional evidence or recovery; model parameters stay fixed.')
    return f

def fig04():
    f=Fig(4,'SAGE | Visual grounding meets semantic exploration','A detailed Converter view links the GUI interaction loop to evidence-guided route decisions',8)
    f.rect(40,160,920,650,'#F7FAFA','#C4D6D5',20)
    f.text(72,180,850,40,'Within-task interaction loop',28,GREEN,True,serif=True)
    f.screen(82,290,200,136,'GUI (schematic)')
    f.box(358,280,230,125,'Converter','State + transitions\n+ segmented history',PALEBLUE,BLUE)
    f.box(682,280,230,125,'Planner','Compare routes\nusing task evidence',PALEGREEN,GREEN)
    f.line([(282,345),(358,345)],BLUE,3); f.line([(588,345),(682,345)],GREEN,3)
    f.box(682,555,230,105,'Solver + Critic','Action / completion\ninspection',stroke=GREEN)
    f.box(358,555,230,105,'Monitor','Observed progress\n+ local experience',PALEORANGE,ORANGE)
    f.line([(798,405),(798,555)],GREEN,3)
    f.line([(682,607),(588,607)],ORANGE,3)
    f.line([(473,555),(473,470),(798,470),(798,405)],ORANGE,2.5)
    f.line([(798,660),(798,696),(310,696),(310,720),(60,720),(60,365),(82,365)],BLUE,2.5)
    f.text(336,736,552,42,'Feedback changes the route assessment',22,GREEN,True,'center')
    f.panel(1000,160,560,650,'Inside the visual-to-semantic mapping',PALEBLUE,BLUE)
    f.box(1032,236,495,84,'Inputs','Goal + screenshot + executed transitions',stroke=BLUE,sz=23)
    f.line([(1280,320),(1280,350)],BLUE)
    f.box(1032,350,495,135,'Describe what is observable','App / page / objects / properties\nPreserve uncertainty and evidence references',stroke=BLUE,sz=23)
    f.line([(1280,485),(1280,515)],BLUE)
    f.box(1032,515,495,110,'Aggregate changes over time','Before → after   •   Changes / unchanged\nOrganize chronological interaction segments',stroke=BLUE,sz=22)
    f.line([(1280,625),(1280,655)],BLUE)
    f.box(1032,655,495,110,'Semantic record for downstream roles','Planner selects routes; Monitor judges progress\nSolver and Critic retain access to screenshots',PALEBLUE,BLUE,21)
    f.line([(473,280),(473,235),(980,235),(980,267),(1032,267)],BLUE,2,True)
    f.footer('Training layer: completed trajectories → candidate role graph → matched-context executability check → subsequent-task trial.')
    return f

def fig05():
    f=Fig(5,'SAGE | Evidence links execution and evolution','Three aligned layers separate GUI actions, task-local reasoning evidence and workflow-level updates',10)
    f.panel(40,152,1520,192,'(a) Execution layer',PALEBLUE,BLUE)
    labels=[('GUI','Screenshot'),('Converter','Semantic record'),('Planner','Route hypothesis'),('Solver / Critic','Action + inspection'),('GUI','New observation')]
    for i,(a,b) in enumerate(labels):
        x=74+i*300; f.box(x,230,250,84,a,b,stroke=BLUE,sz=22)
        if i<4: f.line([(x+250,273),(x+300,273)],BLUE,3)
    f.panel(40,385,1520,184,'(b) Evidence layer  /  current task only',PALEORANGE,ORANGE)
    for x,a,b in [(74,'Observed transitions','Before / after + unknowns'),(474,'Monitor assessments','Progress / blockers / uncertainty'),(874,'Conditional local experience','Applicability + supporting records')]:
        f.box(x,455,360,85,a,b,stroke=ORANGE,sz=21)
    f.line([(599,314),(599,385)],ORANGE,2.5)
    f.line([(254,344),(254,385)],ORANGE,2.5)
    f.line([(1234,497),(1474,497),(1474,364),(799,364),(799,314)],ORANGE,2.5)
    f.text(1260,443,225,40,'Inform next route',18,ORANGE,True,'center')
    f.panel(40,610,1520,194,'(c) Evolution layer  /  training tasks only',PALEPURPLE,PURPLE)
    for i,(a,b) in enumerate([('Completed trajectories','Record role and action context'),('Candidate graph','Edit structure / conditions'),('Paired local trial','Same frozen real context'),('Adopt or retain','Use checked graph next task')]):
        x=74+i*380; f.box(x,680,320,90,a,b,stroke=PURPLE,sz=22)
        if i<3: f.line([(x+320,725),(x+380,725)],PURPLE,2.6,True)
    f.line([(652,540),(652,588),(235,588),(235,610)],PURPLE,2.5,True)
    f.footer('Execution history remains auditable. Local trials stop at the next requested GUI action and perform no GUI interaction.')
    return f

def fig06():
    f=Fig(6,'SAGE | Four stages of the method','From grounded semantic records to route decisions, checked actions and adaptive workflow structure',11)
    cols=[(40,'1  Ground',PALEBLUE,BLUE),(430,'2  Explore',PALEGREEN,GREEN),(820,'3  Interact',PALEORANGE,ORANGE),(1210,'4  Evolve',PALEPURPLE,PURPLE)]
    for x,t,p,c in cols: f.panel(x,160,350,650,t,p,c)
    f.screen(118,241,190,122,'Screenshot (schematic)')
    f.line([(213,402),(213,442)],BLUE)
    f.box(70,442,290,91,'Converter','Goal-aligned description',stroke=BLUE)
    f.line([(213,533),(213,570)],BLUE)
    f.box(70,570,290,145,'Semantic record','Current state\nObserved transitions\nSegmented history',stroke=BLUE)
    f.tag(83,747,265,'Keep unknowns explicit',PALEBLUE,BLUE)
    f.box(460,242,290,105,'Planner','Generate distinct\nroute hypotheses',stroke=GREEN)
    f.line([(605,347),(605,388)],GREEN)
    for y,label,body in [(388,'Hypothesis','Why the route could work'),(489,'Mechanism','How steps advance the target')]:
        f.box(460,y,290,80,label,body,stroke=GREEN,sz=21)
    f.box(460,631,290,125,'Route contract','Expected progress\nAbandonment condition',PALEGREEN,GREEN)
    f.line([(605,569),(605,631)],GREEN)
    f.box(850,242,290,105,'Solver','Ground the next GUI\naction in the observation',stroke=ORANGE)
    f.line([(995,347),(995,388)],ORANGE)
    f.box(850,388,290,105,'Critic','Inspect action / completion\nRequest evidence if needed',stroke=ORANGE)
    f.line([(995,493),(995,534)],ORANGE)
    f.box(850,534,290,105,'Monitor','Assess actual progress\nRecord local evidence',stroke=ORANGE)
    f.box(850,688,290,68,'Continue / revise',fill=PALEORANGE,stroke=ORANGE)
    f.line([(995,639),(995,688)],ORANGE)
    f.box(1240,242,290,105,'Training trajectories','Context + role outputs\n+ executed interactions',stroke=PURPLE,sz=22)
    f.line([(1385,347),(1385,385)],PURPLE,dash=True)
    f.graph(1270,398,220,125,PURPLE,2)
    f.text(1240,548,290,28,'Candidate role graph',21,PURPLE,True,'center')
    f.box(1240,608,290,80,'Check executability','Matched real inputs',stroke=PURPLE,sz=22)
    f.line([(1385,580),(1385,608)],PURPLE,dash=True)
    f.box(1240,725,290,50,'Adopt or keep parent',fill=PALEPURPLE,stroke=PURPLE,sz=21)
    f.line([(1385,688),(1385,725)],PURPLE,dash=True)
    f.line([(360,643),(410,643),(410,222),(605,222),(605,242)],BLUE,2.5)
    for x,y in [(750,290),(1140,290)]: f.line([(x,y),(x+100,y)],INK,2.5,dash=x==1140)
    f.footer('C = Converter; P = Planner; S = Solver; M = Monitor; K = Critic. Candidate topology is schematic. Testing uses a frozen graph.')
    return f

def fig07():
    f=Fig(7,'SAGE | When should the agent change its route?','An evidence-conditioned decision structure connects semantic observations to local recovery and strategic revision',13)
    f.box(44,178,255,112,'Visual evidence','Goal + screenshot\n+ executed interactions',PALEBLUE,BLUE)
    f.box(355,178,255,112,'Converter','Task-relevant state\nand observed transitions',PALEBLUE,BLUE)
    f.line([(299,233),(355,233)],BLUE,3)
    f.box(670,178,280,112,'Planner','Route hypothesis\n+ expected progress',PALEGREEN,GREEN)
    f.line([(610,233),(670,233)],GREEN,3)
    f.box(1040,178,252,112,'Solver + Critic','Action and inspection',PALEBLUE,BLUE)
    f.line([(950,233),(1040,233)],GREEN,3)
    f.box(1040,367,252,105,'Monitor','Compare expected\nand observed changes',PALEORANGE,ORANGE)
    f.line([(1165,290),(1165,367)],ORANGE,3)
    f.diamond(677,350,275,155,'#FCF7E7',ORANGE)
    f.text(712,390,205,74,'What does the\nevidence support?',22,bold=True,align='center')
    f.line([(1040,427),(952,427)],ORANGE,3)
    f.box(46,555,310,112,'Continue the route','Progress signal is observed',PALEGREEN,GREEN)
    f.box(438,555,310,112,'Recover locally','Action error or missing evidence',PALEBLUE,BLUE)
    f.box(831,555,310,112,'Revise the hypothesis','Evidence challenges the route',PALEORANGE,ORANGE)
    f.line([(677,427),(200,427),(200,555)],GREEN,2.7)
    f.line([(756,472),(595,472),(595,555)],BLUE,2.7)
    f.line([(873,472),(986,472),(986,555)],ORANGE,2.7)
    f.tag(269,390,230,'Progress',PALEGREEN,GREEN)
    f.tag(442,487,270,'Error / uncertainty',PALEBLUE,BLUE)
    f.tag(850,493,290,'Conflicting evidence',PALEORANGE,ORANGE)
    f.rect(46,731,1095,68,'#F4F6F8','none',12)
    f.text(70,742,1047,44,'Task-local experience: conditions + conclusion + next step + supporting records',21,align='center')
    for x in [200,595,986]: f.line([(x,667),(x,731)],MUTED,2)
    f.line([(46,764),(27,764),(27,319),(810,319),(810,290)],GREEN,2)
    f.panel(1334,160,226,650,'Graph update',PALEPURPLE,PURPLE)
    f.text(1354,234,185,100,'Completed\ntraining\ntrajectories',21,align='center')
    f.line([(1447,348),(1447,391)],PURPLE,dash=True)
    f.text(1354,392,185,90,'Candidate\nrole graph',22,bold=True,align='center')
    f.line([(1447,491),(1447,533)],PURPLE,dash=True)
    f.text(1354,536,185,86,'Matched-context\nlocal trial',21,align='center')
    f.line([(1447,632),(1447,674)],PURPLE,dash=True)
    f.text(1354,680,185,68,'Subsequent\ntasks',22,bold=True,align='center')
    f.footer('Decision branches summarize Planner / Monitor behavior; they are not a separate learned classifier or a new scoring function.')
    return f

def fig08():
    f=Fig(8,'SAGE | Evolving the reasoning workflow','Candidate structures are checked against recorded contexts before entering subsequent-task trials',17)
    f.panel(40,160,370,650,'(a) Interaction substrate',PALEBLUE,BLUE)
    f.screen(124,240,200,125,'GUI (schematic)')
    f.box(73,427,304,106,'Semantic exploration','Converter → Planner\nSolver / Critic ↔ Monitor',stroke=BLUE,sz=22)
    f.line([(224,405),(224,427)],BLUE)
    f.box(73,594,304,138,'Completed trajectory','Screens + actions\nSemantic state + routes\nRole-level execution context',PALEBLUE,BLUE,22)
    f.line([(224,533),(224,594)],BLUE)
    f.panel(442,160,630,650,'(b) Candidate workflow proposals', '#F8F7F2', '#9A8A5C')
    f.graph(658,241,200,104,'#9A8A5C',0)
    f.text(610,374,285,30,'Parent graph',22,bold=True,align='center')
    f.line([(757,412),(757,449),(588,449),(588,495)],'#9A8A5C',2.5,True)
    f.line([(757,449),(928,449),(928,495)],'#9A8A5C',2.5,True)
    f.graph(496,510,180,105,GREEN,1); f.graph(835,510,180,105,PURPLE,2)
    f.text(484,653,210,55,'Edit information flow',20,GREEN,True,'center')
    f.text(826,653,223,55,'Edit activation rules',20,PURPLE,True,'center')
    f.text(482,727,548,56,'C: Converter   P: Planner   S: Solver\nM: Monitor   K: Critic   |   Illustrative topologies',17,MUTED,align='center')
    f.line([(377,661),(442,661)],PURPLE,2.5,True)
    f.panel(1104,160,456,650,'(c) Check & adopt',PALEGREEN,GREEN)
    f.box(1135,240,395,93,'Static checks','Schema, protocol, reachable execution',stroke=GREEN,sz=22)
    f.line([(1332,333),(1332,371)],GREEN,dash=True)
    f.box(1135,371,395,153,'Paired local trial','Same frozen real input\nParent and candidate model calls\nStop before the next GUI action',stroke=GREEN,sz=22)
    f.line([(1332,524),(1332,564)],GREEN,dash=True)
    f.box(1135,564,395,93,'Pass: subsequent-task trial','Otherwise retain the parent graph',PALEGREEN,GREEN,22)
    f.box(1135,696,395,72,'Final graph frozen for testing',stroke=BLUE,sz=22)
    f.line([(1072,583),(1104,583)],GREEN,2.5,True)
    f.footer('Candidate trials establish local executability. Model weights remain fixed; performance improvement requires separate evaluation.')
    return f

def fig09():
    f=Fig(9,'SAGE | A route evolves through interaction evidence','A schematic episode shows how semantic observations and local feedback inform continued exploration',21)
    f.rect(40,168,1520,580,'#F8FAFC','none',25)
    f.text(75,185,1450,35,'WITHIN ONE TASK  /  a fixed active role graph',24,BLUE,True)
    pts=[(145,490),(455,490),(765,490),(1075,490),(1450,490)]
    f.line(pts,BLUE,5)
    for i,x in enumerate([145,455,765,1075,1407]):
        f.ellipse(x-13,477,26,26,'white',BLUE,3)
        f.text(x-40,516,80,27,f't{i}',22,BLUE,True,'center')
    f.screen(70,266,155,105,'GUI (schematic)')
    f.line([(145,412),(145,477)],BLUE,2)
    f.box(320,250,270,130,'Semantic record','Converter describes\nstate and unknowns',PALEBLUE,BLUE)
    f.line([(455,380),(455,477)],BLUE,2)
    f.box(630,251,270,130,'Route hypothesis','Planner specifies target\nand progress signal',PALEGREEN,GREEN)
    f.line([(765,381),(765,477)],GREEN,2)
    f.box(940,251,270,130,'Unexpected outcome','Monitor records\na blocker with evidence',PALEORANGE,ORANGE)
    f.line([(1075,381),(1075,477)],ORANGE,2)
    f.box(1285,251,245,130,'Revised route','Preserve completed\nsubgoals; change path',PALEGREEN,GREEN)
    f.line([(1407,381),(1407,477)],GREEN,2)
    f.box(70,594,350,102,'Observation → semantics','Describe the goal-relevant state',stroke=BLUE,sz=22)
    f.box(490,594,470,102,'Local experience accumulates','Conditions + exceptions + supporting records',stroke=ORANGE,sz=22)
    f.box(1030,594,500,102,'Action / completion inspection','Solver and Critic still inspect raw screenshots',stroke=BLUE,sz=22)
    f.line([(468,497),(485,514),(485,560),(725,560),(725,594)],ORANGE,2)
    f.line([(1088,497),(1105,514),(1105,560),(850,560),(850,594)],ORANGE,2)
    f.line([(960,645),(1030,645)],ORANGE,2)
    f.rect(40,776,1520,56,PALEPURPLE,'none',12)
    f.text(65,786,1470,35,'BETWEEN TRAINING TASKS     Completed trajectories  →  Candidate graph updates  →  Matched-context checks  →  Next-task trial',20,PURPLE,True,'center')
    f.footer('Illustrative episode sequence, not an empirical success trace. Route revision depends on observed evidence, not elapsed steps alone.')
    return f

def fig10():
    f=Fig(10,'SAGE | From pixels to routes to workflow structure','A hierarchy of representations clarifies what changes within a task and what evolves between training tasks',28)
    f.rect(40,156,340,654,PALEBLUE,'none',24)
    f.text(67,181,286,38,'Visual interaction',27,BLUE,True,serif=True)
    f.screen(100,260,215,140,'GUI (schematic)')
    f.box(74,477,272,108,'Executed transition','Before → action → after',stroke=BLUE,sz=22)
    f.line([(207,440),(207,477)],BLUE)
    f.box(74,655,272,101,'Evidence record','Screenshot + action IDs',stroke=BLUE,sz=22)
    f.line([(207,585),(207,655)],BLUE)
    f.panel(425,156,690,654,'Semantic abstraction and exploration',PALEGREEN,GREEN)
    bands=[(241,PALEBLUE,BLUE,'1  Semantic state','Visible entities, properties and unknowns\nConverter summarizes observed transitions'),(410,PALEGREEN,GREEN,'2  Route hypothesis','Planner relates conditions, mechanisms and goals\nExpected progress + abandonment conditions'),(579,PALEORANGE,ORANGE,'3  Evidence-guided revision','Monitor evaluates changes; local experience informs\ncontinuation, recovery or a different route')]
    for y,p,c,t,b in bands: f.box(464,y,612,128,t,b,'white',c,25)
    f.line([(770,369),(770,410)],GREEN,3); f.line([(770,538),(770,579)],ORANGE,3)
    f.line([(464,643),(445,643),(445,475),(464,475)],ORANGE,2)
    f.line([(346,529),(397,529),(397,305),(464,305)],BLUE,2.5)
    f.tag(488,741,565,'Solver + Critic ground and inspect GUI interactions',PALEBLUE,BLUE)
    f.panel(1160,156,400,654,'Workflow-level adaptation',PALEPURPLE,PURPLE)
    f.graph(1230,245,240,139,PURPLE,2)
    f.text(1192,423,338,56,'Roles + information flow\n+ activation conditions',21,align='center')
    f.box(1192,514,336,83,'Training evidence','Completed task trajectories',stroke=PURPLE,sz=22)
    f.line([(1360,597),(1360,630)],PURPLE,dash=True)
    f.box(1192,630,336,130,'Candidate workflow trial','Matched-context executability\nAdopt or retain parent\nFreeze final graph for testing',stroke=PURPLE,sz=22)
    f.line([(1192,695),(1140,695),(1140,223),(1360,223),(1360,245)],PURPLE,2,True)
    f.line([(1115,735),(1160,735)],PURPLE,2,True)
    f.footer('C = Converter; P = Planner; S = Solver; M = Monitor; K = Critic. No cross-task task-experience retrieval bank is included.')
    return f

if __name__=='__main__':
    figs=[g() for g in [fig01,fig02,fig03,fig04,fig05,fig06,fig07,fig08,fig09,fig10]]
    mx=ET.Element('mxfile',host='app.diagrams.net',type='device')
    checks=[]
    for f in figs:
        mx.append(f.export())
        warnings=[]
        for o in f.items:
            if o['kind']=='text':
                font=ImageFont.truetype(str(BOLD if o['bold'] else FONT),o['size'])
                for s in o['s'].split('\n'):
                    length=font.getlength(s)
                    if length>o['w']+1: warnings.append({'id':o['id'],'text':s,'measured':round(length,1),'width':o['w']})
                if len(o['s'].split('\n'))*o['size']*1.24>o['h']+3: warnings.append({'id':o['id'],'height_overflow':o['s']})
        checks.append({'figure':f.num,'reference':f.ref,'objects':len(f.items),'text_warnings':warnings})
    ET.indent(mx); ET.ElementTree(mx).write(OUT/'SAGE-all-10.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'text-qa.json').write_text(json.dumps(checks,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(checks,ensure_ascii=True,indent=2))
