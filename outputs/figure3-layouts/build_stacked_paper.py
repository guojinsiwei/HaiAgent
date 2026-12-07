from common import Fig, ROOT
import re, json, xml.etree.ElementTree as ET
from PIL import ImageFont

K='#151515'; B='#4275CA'; LB='#DDEBFA'; C='#45B9EC'; G='#638D33'; Y='#FFD45D'; R='#E54136'
class Paper(Fig):
 def text(self,x,y,w,h,s,size=28,color=K,bold=False,align='left',serif=True):
  return super().text(x,y,w,h,s,size,color,bold,align,serif)
 def box(self,x,y,w,h,col='#777777'):
  self.rect(x,y,w,h,'none',col,24,2,dash=True)
 def stack(self,x,y,w,h,fill=LB):
  for d in [16,8,0]:self.rect(x+d,y-d,w,h,fill,B,12,1.8)
 def arrow(self,pts):self.line(pts,B,11,True)
 def person(self,x,y,s=1):
  self.ellipse(x+4*s,y+3*s,44*s,48*s,'#754A2E',K,2.5)
  self.rect(x,y+42*s,52*s,36*s,C,K,13,2.5)
  self.ellipse(x+10*s,y+13*s,32*s,32*s,'#FFD7B3',K,2)
  for dx in [19,32]:self.ellipse(x+dx*s,y+25*s,3*s,4*s,K,'none')
  self.line([(x+23*s,y+36*s),(x+29*s,y+36*s)],K,1.5,False)
 def browser(self,x,y,w,h,kind='names',stack=True):
  if stack:
   for d in [28,14]:self.rect(x+d,y-d,w,h,'#F4F4F4',K,10,2.6)
  self.rect(x,y,w,h,'white',K,10,3)
  self.line([(x,y+31),(x+w,y+31)],K,2.6,False)
  for j,col in enumerate([R,Y,'#00BE61']):self.ellipse(x+13+j*20,y+11,12,12,col,'none')
  if kind=='names':
   for j in range(2):
    self.person(x+24,y+45+j*85,.8);self.text(x+88,y+54+j*85,w-100,48,'Emma',31,K,True)
  elif kind=='edit':
   self.person(x+19,y+49,.7);self.rect(x+77,y+64,w-93,46,'white',B,5,2)
   self.text(x+87,y+64,w-113,44,'Name  |',28)
  elif kind=='review':
   self.text(x+15,y+36,125,36,'Review',26,B,True)
   for j in range(3):self.line([(x+17,y+87+j*18),(x+113-j*10,y+87+j*18)],K,2.3,False)
   self.person(x+w-80,y+44,.7);self.envelope(x+w-92,y+110,71,42)
  else:
   self.rect(x+18,y+47,w-36,h-64,'#ECF6E2',K,3,2)
   self.ellipse(x+w-47,y+57,18,18,Y,K,1.5)
   self.line([(x+20,y+h-26),(x+53,y+73),(x+80,y+100),(x+w-20,y+81)],G,4,False)
 def envelope(self,x,y,w=64,h=42):
  self.rect(x,y,w,h,'#B9E9F8',K,3,2.5)
  self.line([(x+2,y+2),(x+w/2,y+h*.58),(x+w-2,y+2)],K,2,False)
 def robot(self,x,y,s=1,glass=False):
  self.ellipse(x+16*s,y+5*s,92*s,91*s,'#D7E4E9',K,3)
  self.ellipse(x+23*s,y+12*s,78*s,77*s,'white',K,2)
  self.rect(x+26*s,y+85*s,72*s,64*s,'#E8F5FC',K,20,3)
  for xx in [26,74]:self.rect(x+xx*s,y+143*s,25*s,17*s,'#A8CBDF',K,7,2)
  self.rect(x+15*s,y+37*s,94*s,61*s,'white',K,18,3)
  self.rect(x+27*s,y+49*s,70*s,39*s,'#163D55',K,12,2)
  for xx in [8,106]:self.rect(x+xx*s,y+42*s,14*s,39*s,B,K,6,2)
  for xx in [43,77]:self.ellipse(x+xx*s,y+60*s,7*s,12*s,'#45D9F5','none')
  self.line([(x+55*s,y+75*s),(x+62*s,y+79*s),(x+69*s,y+75*s)],'#45D9F5',2.5,False)
  self.ellipse(x+48*s,y+108*s,28*s,28*s,C,K,2)
  self.text(x+48*s,y+108*s,28*s,28*s,'S',int(20*s),'white',True,'center')
  self.line([(x+30*s,y+107*s),(x+8*s,y+123*s)],K,9,False)
  self.line([(x+95*s,y+110*s),(x+123*s,y+89*s)],K,9,False)
  if glass:
   self.line([(x+122*s,y+92*s),(x+136*s,y+64*s)],Y,10,False)
   self.ellipse(x+122*s,y+21*s,47*s,47*s,Y,K,3)
   self.ellipse(x+130*s,y+29*s,31*s,31*s,'#DFF7FF',K,2)
  else:
   self.line([(x+117*s,y+96*s),(x+153*s,y+35*s)],K,12,False)
   self.line([(x+117*s,y+96*s),(x+153*s,y+35*s)],Y,7,False)
 def note(self,x,y,w=105,h=125):
  self.rect(x+8,y+6,w,h,'#FCF8DF',K,9,2.5)
  self.rect(x,y,w,h,'#FFFBE7',K,9,2.5)
  for j in range(3):self.rect(x+12+j*25,y-8,10,20,'white',K,5,2)
  for j in range(3):self.line([(x+17,y+39+j*21),(x+w-18-j*7,y+39+j*21)],K,2.7,False)
  self.rect(x+w-22,y-2,16,46,'#A6D55C',K,2,2)
 def mark(self,x,y,ok=True):
  self.ellipse(x-22,y-22,44,44,G if ok else R,K,2)
  if ok:self.line([(x-12,y),(x-3,y+10),(x+13,y-12)],'white',5,False)
  else:
   self.line([(x-10,y-10),(x+10,y+10)],'white',5,False);self.line([(x-10,y+10),(x+10,y-10)],'white',5,False)
 def net(self,x,y,w=100,h=60,edit=False):
  pts=[(x,y+h),(x+w/2,y),(x+w,y+h)]
  for a,b in [(0,1),(1,2)]:
   ax,ay=pts[a];bx,by=pts[b];d=((bx-ax)**2+(by-ay)**2)**.5
   self.line([(ax+(bx-ax)*12/d,ay+(by-ay)*12/d),(bx-(bx-ax)*12/d,by-(by-ay)*12/d)],K,3,False)
  if edit:self.line([(x+12,y+h),(x+w-12,y+h)],G,3,True)
  for j,(xx,yy) in enumerate(pts):self.ellipse(xx-12,yy-12,24,24,'#9ED33D' if edit and j==1 else C,K,2.5)

f=Paper();W=2200;H=850
f.text(90,5,1090,61,'Within a task: Semantic exploration',42,K,True,'center')
f.text(1280,5,880,61,'Between tasks: Workflow evolution',39,K,True,'center')
f.line([(1232,10),(1232,787)],'#555555',1.7,False,True)
f.line([(25,73),(1205,73)],'#777777',1.3,False,True)
f.line([(1265,73),(2176,73)],'#777777',1.3,False,True)

f.group('Task and observation');f.box(20,112,315,478)
f.browser(46,162,235,228)
f.stack(37,477,267,88);f.text(47,484,246,71,'Find the review\nauthor’s email',29,K,True,'center');f.group(None)
f.arrow([(339,282),(389,282)])
f.group('Semantic converter');f.box(389,112,213,303);f.robot(411,162,.96,True)
f.text(397,331,195,68,'Semantic\nstate',31,K,True,'center');f.group(None)
f.arrow([(604,282),(657,282)])
f.group('Route hypotheses');f.box(657,112,370,303,G);f.stack(674,151,319,232)
for y,label in [(177,'H₀: Profile'),(281,'H₁: Review detail')]:
 f.rect(687,y,293,82,'white','#949494',9,1.6);f.text(705,y+16,262,49,label,31,B,True)
f.group(None)
f.group('Local experience');f.note(1090,159,97,120);f.text(1059,292,158,69,'Local\nlesson',29,K,True,'center');f.group(None)
f.line([(1090,248),(1032,248)],G,3,True,True)

f.arrow([(779,416),(729,470)]);f.arrow([(919,416),(965,470)])
f.text(631,417,110,42,'H₀',28,B,True,'center');f.text(979,417,100,42,'H₁',28,B,True,'center')
f.group('Contradicting evidence');f.box(470,480,321,223,G);f.browser(492,497,274,143,'edit',False)
f.text(482,650,228,41,'Inline edit',30,K,True,'center');f.mark(751,669,False);f.group(None)
f.group('Supporting evidence');f.box(830,480,366,223,G);f.browser(852,497,318,143,'review',False)
f.text(842,650,277,41,'Author → email',30,K,True,'center');f.mark(1156,669);f.group(None)
f.arrow([(649,707),(649,747),(1023,747),(1023,707)])
f.rect(746,724,165,44,LB,B,10,1.7);f.text(751,726,155,38,'Revise',29,K,True,'center')
f.line([(1198,540),(1210,540),(1210,319),(1200,319)],G,2,True,True)
f.text(192,791,790,41,'Task-local memory resets each task',27,K,False,'center')

f.group('Completed training traces');f.box(1267,106,363,251,G);f.stack(1293,150,292,143,'#F2F4F6')
for i,txt in enumerate(['Observation','Action','Feedback']):
 f.ellipse(1310,164+i*39,22,22,[Y,C,'#91C75F'][i],K,1.6);f.text(1350,156+i*39,219,35,txt,28,K,True)
f.text(1282,306,333,40,'Completed traces',32,K,True,'center');f.group(None)
f.arrow([(1635,240),(1696,240)])
f.group('Propose graph');f.box(1698,106,476,251);f.robot(1864,117,.69)
f.rect(1732,218,134,93,'white',K,10,2);f.net(1755,240,88,47)
f.arrow([(1878,272),(1954,272)]);f.rect(1978,218,150,93,'white',K,10,2);f.net(2004,240,96,47,True)
f.text(1780,314,320,39,'Propose G′',32,K,True,'center');f.group(None)
f.arrow([(1937,363),(1937,420)])

f.group('Paired local check');f.box(1664,431,510,297,G)
f.browser(1684,510,134,115,'landscape')
f.line([(1840,561),(1860,561),(1860,497),(1886,497)],B,3,True)
f.line([(1860,561),(1860,598),(1886,598)],B,3,True)
for y,label in [(471,'G'),(573,'G′')]:
 f.rect(1892,y,77,60,LB,B,10,1.8);f.text(1894,y+4,73,50,label,33,K,True,'center')
 f.arrow([(1979,y+30),(2010,y+30)]);f.rect(2035,y,113,60,'white','#888888',9,1.6)
 f.text(2040,y+7,103,46,'action',25,K,False,'center')
f.text(1703,647,430,40,'Paired local check',32,K,True,'center')
f.text(1675,690,489,30,'Same input · next action · zero GUI rollout',24,K,False,'center');f.group(None)
f.arrow([(1659,591),(1609,591)])
f.group('Adopt or retain');f.box(1267,518,341,210,G)
f.rect(1291,544,124,96,'white',K,10,2);f.net(1314,566,77,46)
f.rect(1454,544,124,96,'white',K,10,2);f.net(1477,566,77,46,True)
f.text(1301,652,277,45,'Adopt / retain',32,K,True,'center');f.group(None)
f.arrow([(1439,515),(1439,482)]);f.stack(1349,422,178,53);f.text(1353,429,170,40,'Next task',29,K,True,'center')
f.arrow([(1439,400),(1439,366)])
f.text(1264,791,917,41,'Graph fixed within a task · LLM weights fixed',27,K,False,'center')

dest=f.save('15-stacked-paper','堆叠论文卡片与插画机制图',W,H)
svg=(dest/'Figure3.svg').read_text(encoding='utf-8').replace('font-family="Georgia"','font-family="Times New Roman"')
svg=svg.replace('markerWidth="12" markerHeight="12" refX="11" refY="5"','markerWidth="22" markerHeight="26" refX="20" refY="13"').replace('M0,0 L11,5 L0,10 Z','M0,0 L20,13 L0,26 Z')
(dest/'Figure3.svg').write_text(svg,encoding='utf-8')
tree=ET.parse(dest/'Figure3.drawio')
for cell in tree.getroot().findall('.//mxCell'):
 if 'style' in cell.attrib:cell.set('style',cell.get('style').replace('fontFamily=Georgia','fontFamily=Times New Roman').replace('endSize=9','endSize=6'))
tree.write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
issues=[]
for o in f.items:
 if o['kind']!='text':continue
 ft=ImageFont.truetype('C:/Windows/Fonts/'+('timesbd.ttf' if o['bold'] else 'times.ttf'),o['size'])
 for line in o['s'].split('\n'):
  if ft.getlength(line)>o['w']:issues.append({'text':line,'width':ft.getlength(line),'available':o['w']})
(dest/'text-fit.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2),encoding='utf-8')
(dest/'design-notes.txt').write_text('Style study based on user-supplied reference image (stacked task cards, serif typography, broad blue arrows, cartoon icons, dashed groupings). The illustrated-preview.png is imagegen output; Figure3.drawio/SVG/PDF is a separate editable reconstruction of the same structure, not pixel-identical vectorization. All elements in the editable figure are native geometry/text; no flattened background. Parent and candidate action checks shown neutrally to avoid implying candidate superiority. GUI names and workflow graphs are schematic examples. Within-task route hypotheses update from evidence; local memory resets each task. Across completed training tasks, propose G-prime, compare next-action executability from the same frozen input without GUI rollout, adopt or retain for the next task. Graph fixed within task; LLM weights fixed. This is a style preview, not a final venue-formatted figure.\nCaption: Semantic evidence supports route revision within a task, while completed training traces support workflow proposals and paired local verification between tasks.',encoding='utf-8')
print('Times New Roman fit:',issues)
