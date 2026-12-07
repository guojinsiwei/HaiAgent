from pathlib import Path
import json, math, re, xml.etree.ElementTree as ET
from build_real_case import Case, ROOT

INK='#172831'; MUTED='#69747B'; GHOST='#E1E4E6'; GRAY='#AAB1B5'
BLUE='#309DD0'; GREEN='#7AB651'; PURPLE='#B65DB6'; RED='#D14B3B'
PALE_BLUE='#E7F4FB'; PALE_GREEN='#EAF6DE'; PALE_PURPLE='#F5E8F6'

class Story(Case):
    def t(self,x,y,w,h,s,size=24,bold=True,color=INK,align='left'):
        return self.txt(x,y,w,h,s,size,bold,color,align)
    def edge(self,a,b,c=GRAY,dash=False,sw=5,arrow=True):
        self.line([a,b],c,sw,arrow,dash)
    def node2(self,x,y,c,r=10):
        self.ellipse(x-r,y-r,2*r,2*r,c,INK if c!=GHOST else GHOST,1.6)
        self.ellipse(x-r*.45,y-r*.6,r*.65,r*.65,'#FFFFFF','none')
    def person(self,x,y,c,s=1):
        self.ellipse(x,y,52*s,52*s,c,'none')
        self.ellipse(x+19*s,y+8*s,14*s,14*s,'white','none')
        self.rect(x+12*s,y+26*s,28*s,15*s,'white','none',7*s,0)
    def mail(self,x,y,c,s=1):
        self.rect(x,y,48*s,33*s,'white',c,4*s,2.8)
        self.line([(x+3*s,y+4*s),(x+24*s,y+21*s),(x+45*s,y+4*s)],c,2.8,False)
    def eye(self,x,y,c=INK):
        self.ellipse(x,y,54,32,'white',c,3)
        self.ellipse(x+18,y+7,18,18,c,'none')
        for a,b in [((x+2,y-2),(x-4,y-9)),((x+27,y-4),(x+27,y-13)),((x+52,y-2),(x+58,y-9))]:self.edge(a,b,c,sw=2.5,arrow=False)
    def document(self,x,y,c,s=1):
        self.rect(x+5*s,y-5*s,39*s,46*s,'white',c,3*s,2.3)
        self.rect(x,y,39*s,46*s,'white',c,3*s,2.3)
        for yy in [13,23,33]:self.edge((x+8*s,y+yy*s),(x+30*s,y+yy*s),c,sw=2.2,arrow=False)
    def cursor(self,x,y,c=INK):
        self.line([(x,y),(x+5,y+37),(x+15,y+28),(x+24,y+43),(x+32,y+39),(x+23,y+23),(x+38,y+22),(x,y)],c,3,False)
    def tick(self,x,y,c=GREEN,s=1):
        self.ellipse(x,y,38*s,38*s,c,'none')
        self.line([(x+9*s,y+19*s),(x+16*s,y+26*s),(x+30*s,y+11*s)],'white',3.4*s,False)
    def cross(self,x,y,c=RED,s=1):
        self.ellipse(x,y,34*s,34*s,'white',c,2.6)
        self.line([(x+10*s,y+10*s),(x+24*s,y+24*s)],c,3,False)
        self.line([(x+24*s,y+10*s),(x+10*s,y+24*s)],c,3,False)
    def star(self,x,y,c=GREEN,s=1):
        pts=[]
        for i in range(10):
            a=-math.pi/2+i*math.pi/5;r=(18 if i%2==0 else 8)*s
            pts.append((x+18*s+r*math.cos(a),y+18*s+r*math.sin(a)))
        self.line(pts+[pts[0]],c,3,False)
    def bubble(self,x,y,w,s,c,fill):
        self.rect(x,y,w,44,fill,c,6,2)
        self.t(x+10,y+4,w-20,36,s,23,True,c,'center')
    def panel(self,x,y,w,h,n,label,c):
        if x<600:self.rect(x,y,w,h,'white',INK,19,2.2,True)
        self.ellipse(x+15,y+14,36,36,c,'none')
        self.t(x+15,y+14,36,36,str(n),23,True,'white','center')
        self.t(x+63,y+12,w-78,40,label,27)
    def route(self,x,y,stage):
        # Semantic-route summary. Nodes name observed entities/routes, not individual clicks.
        pts={'r':(42,144),'c':(153,93),'d':(285,49),'l':(285,145),'i':(450,49),'v':(198,206),'a':(354,206),'e':(470,206)}
        edges=[('r','c'),('c','d'),('c','l'),('d','i'),('r','v'),('v','a'),('a','e')]
        active=({('r','c'),('c','d'),('c','l')} if stage==1 else {('r','c'),('c','d'),('d','i')} if stage==2 else {('r','v'),('v','a'),('a','e')})
        color=[BLUE,GREEN,PURPLE][stage-1]
        for a,b in edges:
            p,q=pts[a],pts[b];c=color if (a,b) in active else GHOST
            self.edge((x+p[0],y+p[1]),(x+q[0]-10,y+q[1]),c,sw=6)
        used={v for pair in active for v in pair}
        for k,(xx,yy) in pts.items():
            if stage==1 and k in ['d','l']:continue
            self.node2(x+xx,y+yy,color if k in used else GHOST,10)
        for k,dx,dy,w,s in [('r',-30,31,126,'Review #351'),('c',-54,-42,120,'Customers'),('d',-52,-42,125,'Emma Davis'),('l',-53,16,125,'Emma Lopez'),('i',-58,18,135,'Inline edit'),('v',-58,17,130,'Review detail'),('a',-44,17,95,'Author')]:
            if k not in used:continue
            xx,yy=pts[k];self.t(x+xx+dx,y+yy+dy,w,31,s,20,True,INK if k in used else GRAY,'center')
        self.mail(x+450,y+184,color if stage==3 else GHOST,.85)
        if stage==1:
            self.t(x+416,y+102,70,56,'?',43,True,RED,'center')
            self.person(x+272,y+36,BLUE,.5);self.person(x+272,y+132,BLUE,.5)
        if stage==2:
            self.line([(x+450,y+32),(x+450,y+6),(x+370,y+6),(x+370,y+37)],GREEN,4,True,True)
            self.cursor(x+448,y+27,GREEN)
            self.cross(x+477,y+83,RED,.7)
        if stage==3:self.tick(x+488,y+187,GREEN,.65)

f=Story();W=1200;H=1515
# A compact stacked-paper task prompt, recalling the reference's visual hierarchy.
for dx,dy in [(0,0),(5,5),(10,10)]:f.rect(38+dx,19+dy,1110,55,PALE_GREEN,'#649047',7,1.8)
f.t(64,32,1036,38,'Find the email of the customer most unhappy with Olivia zip jacket.',27)
f.mail(1100,40,'#5A913A',.65)
f.t(32,102,540,38,'CASE TRACE',29)
f.t(632,102,540,38,'MECHANISM',29)
f.line([(600,105),(600,1418)],'#B8BDC0',2,False)
f.rect(630,159,540,1214,'white',INK,19,2.2,True)

ys=[159,551,943];hs=[328,328,430]
for n,y,h,label,c in zip([1,2,3],ys,hs,['Two candidates','Name clicks repeat','Revisit the review'],[BLUE,GREEN,PURPLE]):
    f.panel(30,y,540,h,n,label,c)
    f.route(39,y+48,n)
    f.edge((580,y+160),(620,y+160),c,sw=3.8)

f.bubble(96,498,406,'Which Emma wrote the review?',RED,'#FFF0E8')
f.bubble(102,890,396,'E13–E15 · still unresolved',RED,'#FFF0E8')
f.t(65,1250,470,35,'E16 → E17 → E18',22,True,PURPLE,'center')
f.shot('F18',52,1290,497,62,(320,466,350,43),False)
f.t(396,1341,151,24,'F18 · original',17,True,MUTED,'right')

# Mechanism 1: one review, two known candidates, unresolved authorship.
x=630;y=ys[0]
f.panel(x,y,540,328,1,'Represent uncertainty',BLUE)
f.document(x+30,y+86,BLUE,1.2)
f.t(x+14,y+148,98,34,'#351',23,True,BLUE,'center')
f.t(x+109,y+82,123,32,'Known',22,True,BLUE)
f.t(x+109,y+116,190,59,'Olivia\nNickname: Emma',23)
f.edge((x+240,y+140),(x+307,y+140),BLUE,sw=5)
f.edge((x+307,y+140),(x+397,y+92),BLUE,True,4)
f.edge((x+307,y+140),(x+397,y+211),BLUE,True,4)
f.person(x+409,y+58,BLUE,.88);f.person(x+409,y+181,BLUE,.88)
f.t(x+340,y+105,177,36,'Emma Davis',23,True,INK,'center')
f.t(x+340,y+229,177,36,'Emma Lopez',23,True,INK,'center')
f.t(x+273,y+170,70,54,'?',42,True,RED,'center')
f.t(x+38,y+277,465,36,'Known candidates  ≠  confirmed author',23,True,INK,'center')
f.t(x+30,499,480,40,'Keep the missing link explicit',23,True,BLUE,'center')

# Mechanism 2: unchanged author uncertainty, observed by the monitor.
y=ys[1]
f.panel(x,y,540,328,2,'Detect stalled progress',GREEN)
for xx,lab in [(x+63,'Before'),(x+342,'After')]:
    f.person(xx+17,y+89,GRAY,.83)
    f.person(xx+77,y+89,GRAY,.83)
    f.t(xx-4,y+145,161,36,lab,24,True,INK,'center')
    f.t(xx+31,y+188,90,54,'?',43,True,RED,'center')
f.eye(x+243,y+103,GREEN)
f.edge((x+221,y+127),(x+239,y+127),GREEN,sw=4)
f.edge((x+300,y+127),(x+336,y+127),GREEN,sw=4)
f.t(x+242,y+188,56,47,'=',40,True,GRAY,'center')
f.line([(x+448,y+260),(x+448,y+283),(x+104,y+283),(x+104,y+258)],GREEN,4,True,True)
f.rect(x+171,y+261,204,43,'white','none',0,0)
f.t(x+171,y+263,204,38,'No new evidence',22,True,INK,'center')
f.cross(x+476,y+191,RED,.85)
f.t(x+30,891,480,40,'Repeated action → revise the route',23,True,GREEN,'center')

# Mechanism 3: the task-local memory preserves the useful prefix and guides redirection.
y=ys[2]
f.panel(x,y,540,430,3,'Retain, redirect, verify',PURPLE)
for d in [8,4,0]:f.rect(x+102+d,y+77-d,333,47,'white',PURPLE,4,1.8)
f.document(x+58,y+78,PURPLE,.76)
f.t(x+112,y+82,311,37,'#351 · Emma · Olivia',24,True,PURPLE,'center')
f.t(x+110,y+132,320,30,'Task-local memory',21,True,MUTED,'center')
f.line([(x+270,y+167),(x+270,y+184),(x+93,y+184),(x+93,y+240)],PURPLE,4.5,True)
f.node2(x+93,y+251,BLUE,11)
f.edge((x+104,y+248),(x+284,y+210),GHOST,sw=5)
f.node2(x+298,y+207,GHOST,10)
f.t(x+283,y+170,204,34,'Name-cell route',22,True,GRAY)
f.cross(x+459,y+209,RED,.7)
f.edge((x+105,y+255),(x+284,y+280),PURPLE,sw=6)
f.node2(x+298,y+282,PURPLE,11)
f.edge((x+311,y+282),(x+455,y+282),PURPLE,sw=6)
f.mail(x+459,y+265,PURPLE,.9)
f.t(x+29,y+270,131,37,'Review #351',21,True,INK,'center')
f.t(x+224,y+300,155,35,'Review detail',22,True,PURPLE,'center')
f.t(x+422,y+306,101,35,'Email',22,True,PURPLE,'center')
f.line([(x+44,y+350),(x+496,y+350)],'#E4DBE6',2,False)
f.document(x+64,y+369,INK,.62);f.t(x+100,y+370,82,33,'Olivia',22)
f.star(x+201,y+368,'#E7A632',.8);f.t(x+237,y+370,83,33,'1 star',22)
f.person(x+335,y+364,PURPLE,.65);f.t(x+375,y+370,85,33,'Author',21)
f.tick(x+472,y+368,GREEN,.82)

# Compact final answer, visually corresponding to the green success cue in the reference.
f.rect(131,1400,936,57,PALE_GREEN,'#628F42',5,2.3)
f.tick(148,1409,GREEN,1)
f.t(199,1407,681,43,'emma.lopez@gmail.com',31,True,INK,'center')
f.t(869,1412,178,34,'Official score: 1',22,True,'#456D2C','center')
f.t(30,1470,1140,31,'WebArena Verified #244 · semantic routes are schematic summaries of the archived trace',20,True,MUTED,'center')

d=f.save_case('26-reference-case-story','参照图叙事重绘 · 案例与机制',W,H)
# Smaller, crisp arrowheads and tighter dashed outlines; all objects remain native draw.io elements.
svg=(d/'Figure3.svg').read_text(encoding='utf8')
svg=svg.replace('stroke-dasharray="9 7"','stroke-dasharray="6 5"')
svg=svg.replace('markerWidth="12" markerHeight="12" refX="11" refY="5"','markerWidth="15" markerHeight="14" refX="13" refY="6"')
svg=svg.replace('M0,0 L11,5 L0,10 Z','M0,0 L13,6 L0,12 Z')
(d/'Figure3.svg').write_text(svg,encoding='utf8')
tree=ET.ElementTree(ET.fromstring((d/'Figure3.drawio').read_text(encoding='utf8')))
for c in tree.findall('.//mxCell'):
    style=c.get('style','')
    if c.get('edge')=='1':style=style.replace('endSize=9','endSize=10')
    c.set('style',style.replace('dashPattern=9 7','dashPattern=6 5'))
tree.write(d/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
record.update(mechanism_scope='Three aligned stages: two Emma candidates and unresolved author identity; E13-E15 repeated interaction with visual_monitor_stalled; D3 uses M2/M3/M5 and E16-E18 navigates back to review 351, whose F18 supports the answer. No claim of Critic invocation or measured evolution benefit.',
              topology='The repeated route map is a semantic summary, not an exact search tree or click graph. Grey branches show context; color shows the focus of each narrative stage. No new experimental rollouts.',
              style_reference='User-provided RE-TRAC figure: compact repeated route maps, dashed local panels, colored node paths, terse status cues. No reused paper pixels or robot icons.',
              source_font_note='Labels 20-31 px on a 1200px-wide source; 17px only for F18 provenance, repeated in caption. Preview at 7.2in paper width.')
(d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print(d)
