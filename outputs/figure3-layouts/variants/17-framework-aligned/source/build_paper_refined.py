from pathlib import Path
source=Path(__file__).with_name('build_stacked_paper.py').read_text(encoding='utf-8')
exec(source.split('\nf=Paper()')[0],globals())
K='#242424'; B='#446E9D'; LB='#EEF3F8'; C='#D2E2EE'; G='#587C56'; Y='#E5E9ED'; R='#AB514A'

class Refined(Paper):
 def text(self,x,y,w,h,s,size=28,color=K,bold=False,align='left',serif=True):
  if size<33:bold=False
  return Fig.text(self,x,y,w,h,s,size,color,bold,align,True)
 def box(self,x,y,w,h,col='#777777'):
  self.rect(x,y,w,h,'none','#929292',12,1.4,dash=True)
 def stack(self,x,y,w,h,fill=LB):
  for d in [14,7,0]:self.rect(x+d,y-d,w,h,'white' if d else fill,'#70869D',5,1.5)
 def arrow(self,pts):self.line(pts,B,6,True)
 def person(self,x,y,s=1):
  self.ellipse(x+15*s,y+10*s,25*s,25*s,C,K,1.6)
  self.rect(x+5*s,y+40*s,45*s,31*s,C,K,12,1.6)
 def browser(self,x,y,w,h,kind='names',stack=True):
  if stack:
   for d in [24,12]:self.rect(x+d,y-d,w,h,'white','#7B7B7B',5,1.6)
  self.rect(x,y,w,h,'white',K,5,1.8)
  self.line([(x,y+28),(x+w,y+28)],K,1.5,False)
  for j in range(3):self.ellipse(x+13+j*15,y+10,7,7,'#BCC5CD','none')
  if kind=='names':
   for j in range(2):
    self.person(x+24,y+45+j*85,.8);self.text(x+88,y+54+j*85,w-100,48,'Emma',31)
   self.line([(x+16,y+130),(x+w-16,y+130)],'#D4D7DB',1,False)
  elif kind=='edit':
   self.person(x+19,y+49,.7);self.rect(x+77,y+64,w-93,46,'white',B,3,1.5)
   self.text(x+87,y+64,w-113,44,'Name  |',28)
  elif kind=='review':
   self.text(x+15,y+36,125,36,'Review',26,B)
   for j in range(3):self.line([(x+17,y+87+j*15),(x+113-j*10,y+87+j*15)],'#727272',1.7,False)
   self.person(x+w-80,y+35,.6);self.envelope(x+w-91,y+99,65,33)
  else:
   for j in range(3):
    self.rect(x+15,y+43+j*20,w-30,12,LB if j==0 else '#F3F3F3',B if j==0 else 'none',0,1)
    self.line([(x+21,y+49+j*20),(x+w-40,y+49+j*20)],B if j==0 else '#999999',1.5,False)
 def envelope(self,x,y,w=64,h=42):
  self.rect(x,y,w,h,LB,K,2,1.6)
  self.line([(x+2,y+2),(x+w/2,y+h*.6),(x+w-2,y+2)],K,1.4,False)
 def robot(self,x,y,s=1,glass=False):
  if glass:
   xx=x-3;yy=y+19
   self.rect(xx,yy,83*s,139*s,'white',K,3,1.7)
   self.line([(xx,yy+21*s),(xx+83*s,yy+21*s)],K,1.3,False)
   for j in range(3):
    self.rect(xx+12*s,yy+(40+j*29)*s,58*s,15*s,LB if j==0 else '#F2F2F2',B if j==0 else '#ACACAC',1,1.3)
   self.line([(xx+83*s,yy+75*s),(xx+98*s,yy+75*s)],B,1.7,False)
   for j in range(3):
    y2=yy+(25+j*47)*s
    self.line([(xx+98*s,yy+75*s),(xx+98*s,y2+15*s),(xx+114*s,y2+15*s)],B,1.4,False)
    self.rect(xx+114*s,y2,64*s,30*s,'white',B,3,1.5)
    self.line([(xx+122*s,y2+10*s),(xx+166*s,y2+10*s)],B,2,False)
    self.line([(xx+122*s,y2+20*s),(xx+151*s,y2+20*s)],'#A2ABB3',1.4,False)
  else:
   self.net(x+20,y+30,98,48,True)
 def note(self,x,y,w=105,h=125):
  self.rect(x,y,w,h,'white',K,4,1.7)
  for j in range(3):self.line([(x+15,y+40+j*21),(x+w-17-j*5,y+40+j*21)],'#686868',2,False)
  self.rect(x+w-22,y-1,12,29,'#D5E2D2',G,1,1.3)
 def mark(self,x,y,ok=True):
  self.ellipse(x-17,y-17,34,34,'white',G if ok else R,1.7)
  if ok:self.line([(x-9,y),(x-2,y+7),(x+11,y-8)],G,3,False)
  else:
   self.line([(x-7,y-7),(x+7,y+7)],R,3,False);self.line([(x-7,y+7),(x+7,y-7)],R,3,False)
 def net(self,x,y,w=100,h=60,edit=False):
  pts=[(x,y+h),(x+w/2,y),(x+w,y+h)]
  for a,b in [(0,1),(1,2)]:
   ax,ay=pts[a];bx,by=pts[b];d=((bx-ax)**2+(by-ay)**2)**.5
   self.line([(ax+(bx-ax)*10/d,ay+(by-ay)*10/d),(bx-(bx-ax)*10/d,by-(by-ay)*10/d)],K,1.7,False)
  if edit:self.line([(x+10,y+h),(x+w-10,y+h)],G,2,True,True)
  for xx,yy in pts:self.ellipse(xx-10,yy-10,20,20,C,K,1.5)

layout=source.split('\nf=Paper()')[1]
layout='\nf=Refined()'+layout
layout=layout.replace("'15-stacked-paper','堆叠论文卡片与插画机制图'","'16-paper-refined','克制线稿与证据卡片'")
layout=layout.replace("[Y,C,'#91C75F']","['#FFFFFF',C,'#D5E2D2']")
layout=layout.replace("markerWidth=\"22\" markerHeight=\"26\" refX=\"20\" refY=\"13\"","markerWidth=\"17\" markerHeight=\"18\" refX=\"16\" refY=\"9\"")
layout=layout.replace('M0,0 L20,13 L0,26 Z','M0,0 L16,9 L0,18 Z')
exec(layout,globals())
(dest/'design-notes.txt').write_text('Revision of variant 15. Same layout and mechanism; flat vector-native paper diagram. Removed robots, cartoon portraits, decorative notebook, landscape thumbnail, saturated multi-color icons and heavy body type. Screenshot extraction, evidence snippets and graph edits replace mascots. All objects are editable; native vector source uses no generated background. illustrated-preview.png is a separate imagegen style revision, not a pixel-identical rendering of the editable source. Parent/candidate action outputs neutral. Graphs and GUI are schematic. Source text remains Times New Roman, verified for width. This is a style preview, not venue-final print approval.',encoding='utf-8')
