from pathlib import Path
import xml.etree.ElementTree as E
import json
B=Path(__file__).resolve().parent
class Figure:
 def __init__(self,name,colors,font):
  self.name=name;self.colors=colors;self.font=font;self.n=0
  self.xml=E.Element('mxfile',host='app.diagrams.net');d=E.SubElement(self.xml,'diagram',name='ZH overview',id='ZH')
  m=E.SubElement(d,'mxGraphModel',page='1',pageWidth='2200',pageHeight='1050',grid='1',gridSize='10');self.root=E.SubElement(m,'root');E.SubElement(self.root,'mxCell',id='0');E.SubElement(self.root,'mxCell',id='1',parent='0')
 def box(self,x,y,w,h,fill='white',stroke='#385365',radius=12,extra='',label='',size=24):
  self.n+=1;i=f'n{self.n}'
  c=E.SubElement(self.root,'mxCell',id=i,parent='1',vertex='1',value=label,style=f'rounded={int(radius>0)};absoluteArcSize=1;arcSize={radius};html=0;whiteSpace=wrap;fillColor={fill};strokeColor={stroke};strokeWidth=2;fontColor=#172e3b;fontFamily={self.font};fontSize={size};spacing=8;{extra}')
  E.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),attrib={'as':'geometry'});return i
 def txt(self,x,y,w,h,s,size=24,bold=False,color='#172e3b',align='center'):
  return self.box(x,y,w,h,'none','none',0,f'shape=text;spacing=0;align={align};verticalAlign=middle;fontStyle={int(bold)};fontColor={color};',s,size)
 def line(self,pts,color='#4b765b',dash=False,arrow=True,width=3):
  self.n+=1;c=E.SubElement(self.root,'mxCell',id=f'e{self.n}',parent='1',edge='1',style=f'html=0;rounded=1;strokeColor={color};strokeWidth={width};endArrow={"block" if arrow else "none"};endSize=8;'+('dashed=1;dashPattern=7 5;' if dash else ''))
  g=E.SubElement(c,'mxGeometry',relative='1',attrib={'as':'geometry'})
  for name,(x,y) in [('sourcePoint',pts[0]),('targetPoint',pts[-1])]:E.SubElement(g,'mxPoint',x=str(x),y=str(y),attrib={'as':name})
  if len(pts)>2:
   a=E.SubElement(g,'Array',attrib={'as':'points'})
   for x,y in pts[1:-1]:E.SubElement(a,'mxPoint',x=str(x),y=str(y))
 def dot(self,x,y,r=7,fill='#b8d7ce'):self.box(x-r,y-r,2*r,2*r,fill,'#385365',0,'shape=ellipse;')
 def icon(self,kind,x,y,s=1):
  # All icon components remain native shapes/lines, not image objects.
  if kind=='screen':
   self.box(x,y,80*s,58*s,'#edf5fb',radius=5);self.box(x+8*s,y+12*s,17*s,37*s,'#bfd7ed','none',2);self.box(x+32*s,y+12*s,39*s,7*s,'#d4e5cd','none',0)
   for j in range(3):self.line([(x+32*s,y+(27+9*j)*s),(x+69*s,y+(27+9*j)*s)],'#8da8b4',False,False,2)
   self.line([(x+40*s,y+58*s),(x+40*s,y+68*s)],'#385365',False,False,2);self.line([(x+23*s,y+68*s),(x+57*s,y+68*s)],'#385365',False,False,3)
  elif kind=='doc':
   self.box(x+5*s,y+5*s,50*s,62*s,'#c6dcec',radius=4);self.box(x,y,50*s,62*s,'#fffdf2',radius=4)
   for j in range(4):self.line([(x+10*s,y+(15+10*j)*s),(x+40*s,y+(15+10*j)*s)],'#78919b',False,False,2)
  elif kind=='robot':
   self.box(x,y+12*s,65*s,46*s,'#d3dbf3',radius=12);self.line([(x+32*s,y+12*s),(x+32*s,y+1*s)],'#385365',False,False,2);self.dot(x+32*s,y,4*s,'#f4b89f')
   self.dot(x+18*s,y+31*s,3*s,'#385365');self.dot(x+47*s,y+31*s,3*s,'#385365');self.line([(x+23*s,y+46*s),(x+42*s,y+46*s)],'#385365',False,False,2)
  elif kind=='lens':
   self.box(x,y,42*s,42*s,'#fff4d5',radius=0,extra='shape=ellipse;');self.line([(x+35*s,y+35*s),(x+57*s,y+57*s)],'#385365',False,False,5);self.line([(x+12*s,y+21*s),(x+29*s,y+21*s)],'#78919b',False,False,2)
  elif kind=='chip':
   self.box(x+10*s,y+10*s,50*s,50*s,'#c5e3dc',radius=5);self.txt(x+10*s,y+15*s,50*s,38*s,'LLM',17*s,True)
   for j in range(4):
    for a,b,c,d in [(0,18+j*11,10,18+j*11),(60,18+j*11,70,18+j*11),(18+j*11,0,18+j*11,10),(18+j*11,60,18+j*11,70)]:self.line([(x+a*s,y+b*s),(x+c*s,y+d*s)],'#385365',False,False,2)
  elif kind=='cursor':
   self.box(x,y,44*s,54*s,'#f8d6b8',radius=0,extra='shape=triangle;direction=south;rotation=-25;');self.line([(x+24*s,y+43*s),(x+39*s,y+64*s)],'#385365',False,False,5)
 def graph(self,x,y,scale=1,labels=True,updated=False):
  coords=[(0,30),(60,0),(120,30),(60,63)]
  for a,b in [(0,1),(1,2),(0,3),(3,2)]:
   p,q=coords[a],coords[b];self.line([(x+p[0]*scale,y+p[1]*scale),(x+q[0]*scale,y+q[1]*scale)],'#79968a',False,True,2)
  if updated:self.line([(x+60*scale,y+15*scale),(x+60*scale,y+48*scale)],'#c08c68',True,True,2)
  for (a,b),label in zip(coords,['C','P','S','M']):
   self.dot(x+a*scale,y+b*scale,14*scale,'#e2eee7')
   if labels:self.txt(x+a*scale-12,y+b*scale-12,24,24,label,17,True)
 def save(self):
  # Bind real connectors to nearby native shapes while preserving authored ports.
  shapes=[]
  for c in self.root.findall('mxCell'):
   if c.get('vertex')=='1' and 'shape=text' not in c.get('style',''):
    g=c.find('mxGeometry');x,y,w,h=[float(g.get(k)) for k in ('x','y','width','height')]
    if w*h<280000:shapes.append((c,x,y,w,h))
  for c in self.root.findall('mxCell'):
   if c.get('edge')!='1' or 'endArrow=block' not in c.get('style',''):continue
   for end,prefix in [('source','exit'),('target','entry')]:
    p=c.find(f"mxGeometry/mxPoint[@as='{end}Point']");px,py=float(p.get('x')),float(p.get('y'))
    def rank(v):
     _,x,y,w,h=v;dist=max(x-px,0,px-x-w)**2+max(y-py,0,py-y-h)**2
     return dist,w*h
    target,x,y,w,h=min(shapes,key=rank);c.set(end,target.get('id'));c.set('style',c.get('style')+f'{prefix}X={(px-x)/w};{prefix}Y={(py-y)/h};{prefix}Perimeter=0;')
  E.indent(self.xml);E.ElementTree(self.xml).write(B/(self.name+'.drawio'),encoding='utf-8',xml_declaration=True)

def build(name,colors,font):
 f=Figure(name,colors,font);peach,green,blue=colors
 f.txt(35,12,2100,45,'ZH: Semantic Exploration with Evolving Agent Workflows',34,True)
 # Three clearly differentiated paper-style regions.
 f.box(25,80,340,830,peach,'none',30)
 f.box(390,80,1080,830,green,'none',30)
 f.box(1495,80,680,830,blue,'none',30)
 f.txt(40,95,310,44,'(a) Task & Workflow',29,True)
 f.txt(410,95,1040,44,'(b) Task-local Semantic Exploration',30,True)
 f.txt(1515,95,640,44,'(c) Workflow Evolution',30,True)
 # Left: actual task inputs and graph binding.
 f.box(50,162,290,130,'#fffdfa','#a5aaa5',16)
 f.icon('doc',68,193,.85);f.txt(130,186,190,36,'Task instruction',25,True);f.txt(130,225,190,38,'Goal and constraints',21)
 f.box(50,320,290,162,'#fffdfa','#a5aaa5',16)
 f.icon('screen',72,352,1.05);f.txt(170,348,152,48,'GUI screenshot',24,True);f.txt(172,402,150,50,'Current visible\nobservation',21)
 f.line([(195,292),(195,320)],'#9b8b77')
 f.box(50,524,290,220,'#fffdfa','#a5aaa5',16,extra='dashed=1;dashPattern=7 5;')
 f.txt(60,538,270,40,'Active role graph',26,True)
 f.graph(126,603,1)
 f.txt(65,683,260,45,'Illustrative; roles are conditional',18)
 f.box(50,776,290,100,'#fffdfa','#a5aaa5',16);f.icon('chip',69,790,.85);f.txt(145,795,180,56,'Frozen base LLM\nShared by all roles',21,True)
 # Upper runtime loop, with iconic entities and a visible return path.
 f.box(415,160,1030,230,'#ffffff','#59705c',20)
 f.txt(440,171,980,35,'Graph-controlled interaction',27,True)
 f.icon('robot',465,232,1);f.txt(437,309,120,38,'Agent',23,True)
 f.icon('cursor',680,231,.85);f.txt(620,309,170,38,'GUI action',23,True)
 f.icon('screen',898,227,1);f.txt(852,309,175,38,'Environment',23,True)
 f.icon('lens',1153,226,1);f.txt(1080,309,210,38,'Observation',23,True)
 for x1,x2 in [(545,658),(746,877),(993,1134)]:f.line([(x1,270),(x2,270)])
 f.line([(1218,268),(1380,268),(1380,365),(440,365),(440,260),(465,260)])
 f.txt(1240,214,160,38,'Feedback',21,False,'#4b765b')
 f.line([(340,402),(375,402),(375,270),(415,270)])
 f.line([(340,632),(375,632),(375,365),(415,365)],'#78919b',True)
 f.line([(1445,340),(1480,340),(1480,214),(1520,214)],'#78919b',True)
 # Lower inset: semantic machinery represented as concrete structures.
 f.box(415,430,1030,445,'#fcf8e5','#59705c',22)
 f.txt(435,443,990,40,'Inside the agent: evidence-guided route revision',27,True)
 f.line([(630,390),(630,430)],'#78919b',True,False,2);f.line([(1270,390),(1370,430)],'#78919b',True,False,2)
 f.box(442,507,255,198,'#f6f9fc','#8aa6b6',12)
 f.icon('lens',459,524,.65);f.txt(508,522,175,42,'Semantic state',23,True)
 f.txt(458,576,225,96,'App / surface\nVisible facts\nUnknown conditions',23,False,align='left')
 f.box(733,507,392,198,'#f4faf7','#8ca895',12)
 f.txt(746,518,366,40,'Semantic route hypothesis',25,True)
 # Two branches teach that route diversity is semantic, not click diversity.
 f.dot(765,597,7,'#d4e5cd');f.line([(777,597),(804,575),(820,575)],'#b08b79',False,True,2)
 f.line([(777,597),(804,629),(820,629)],'#4b765b',False,True,2)
 f.txt(828,560,275,35,'A: failed premise → abandon',20,False,'#9b6046',align='left')
 f.txt(828,613,275,35,'B: revised premise → act',20,True,'#477553',align='left')
 f.txt(748,663,362,28,'Progress signal + abandon condition',20)
 f.box(1161,507,255,198,'#fffdf1','#aaa37c',12)
 f.icon('doc',1180,524,.6);f.txt(1220,521,180,45,'Progress check',22,True)
 f.txt(1180,580,215,90,'Progress\nStalled\nUncertain',23,False,align='center')
 f.line([(697,599),(733,599)],'#4b765b',False,True,2)
 f.line([(1161,599),(1125,599)],'#4b765b',False,True,2)
 f.box(443,744,972,107,'#f8faf0','#9aab8f',12)
 f.icon('doc',465,761,.8);f.txt(535,754,365,38,'Task-local conditional experience',23,True)
 f.txt(535,793,515,39,'condition · lesson · avoid_when · source_steps',20,False,align='left')
 f.txt(1124,764,270,58,'Executed-step evidence\nReset at each new task',20,False,'#52754f')
 f.line([(930,744),(930,705)],'#4b765b',False,True,2)
 f.line([(1288,705),(1288,744)],'#4b765b',False,True,2)
 # Right side: no cross-task memory bank; workflow adaptation only.
 f.box(1520,160,630,108,'#fffef2','#8799aa',16);f.icon('doc',1542,179,.95)
 f.txt(1620,177,505,40,'Completed training trajectories',26,True)
 f.txt(1620,218,505,30,'Real observations, actions and feedback',22)
 f.line([(1835,268),(1835,300)])
 f.box(1520,300,630,176,'#fffef2','#8799aa',16)
 f.txt(1536,312,600,38,'① Propose a revised workflow',27,True)
 f.graph(1580,389,.8);f.line([(1710,412),(1775,412)],'#78919b');f.graph(1818,389,.8,updated=True)
 f.txt(1962,366,170,88,'Roles\nGates\nInformation flow',22)
 f.line([(1835,476),(1835,508)])
 f.box(1520,508,630,242,'#fffef2','#8799aa',16)
 f.txt(1535,519,600,40,'② Paired real-fragment verification',26,True)
 f.box(1542,574,168,133,'#eef5fb','#b1bfca',9);f.icon('screen',1580,586,.8);f.txt(1550,652,152,46,'Same screenshot\n& decision prefix',18)
 f.line([(1710,610),(1740,610),(1740,595),(1770,595)],'#78919b',False,True,2)
 f.line([(1710,663),(1740,663),(1740,681),(1770,681)],'#78919b',False,True,2)
 f.box(1770,574,343,49,'#e6f0e7','#94ab96',9,label='Parent graph → next action',size=22)
 f.box(1770,650,343,49,'#fbeadd','#c0a18a',9,label='Candidate graph → next action',size=22)
 f.txt(1560,710,550,30,'Protocol / executability check · zero GUI rollout',20)
 f.line([(1835,750),(1835,782)])
 f.box(1520,782,630,94,'#f4faf0','#8799aa',16)
 f.txt(1540,790,590,34,'③ Accept an executable workflow version',25,True)
 f.txt(1540,828,590,34,'Bind the graph at the next task boundary',22)
 # Outer loop and concise caption.
 f.line([(1835,876),(1835,955),(15,955),(15,634),(50,634)],'#5d956a',False,True,4)
 f.txt(665,914,825,35,'Workflow update for subsequent tasks',27,True,'#4b765b')
 f.txt(50,990,2100,30,'ZH overview. Task-local experience guides semantic exploration; completed training traces support workflow evolution.',25,False,'#293e49')
 f.txt(50,1027,2100,20,'Configurable roles: C = Converter, P = Planner, M = Monitor, S = Solver. The workflow graph stays fixed during each task.',18,False,'#59705c')
 f.save()

variants=[('01-ZH-SkillPro-style',['#f6f9fc','#f4faf7','#e7f3e7'],'Times New Roman'),('02-ZH-TACO-style',['#fde9df','#e2ebdb','#e4ecf5'],'Arial'),('03-ZH-paper-overview',['#f6f9fc','#edf6ed','#e4ecf5'],'Times New Roman'),('04-ZH-soft-outline',['#fde9df','#f8faf0','#e4ecf5'],'Trebuchet MS'),('05-ZH-compact-editorial',['#f3f5f6','#f4faf7','#e7f3e7'],'Arial')]
for args in variants:build(*args)
(B/'manifest.json').write_text(json.dumps({'project':'ZH','scope':'Current ZH without cross-task memory','variants':[v[0] for v in variants],'shared_structure':'Source-grounded three-panel overview, reference-driven style variants','source':'projects/ZH/additive and zh-memory-ablation50-20261110/DEPLOYMENT.json','initial_graph':'single solver; drawn multi-role graph is illustrative/configurable','graph_updates':'next task boundary','fragment_check':'local executable trial; not proof of task-score improvement'},indent=2),encoding='utf-8')
