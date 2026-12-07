from pathlib import Path
import math,json
from build_real_case import Case,ROOT

INK='#172B37'; BLUE='#319ED1'; GREEN='#72B747'; PURPLE='#B95FAE'
GRAY='#D3D7D9'; OLD='#A9C8D7'; SOFT='#F6F7F7'; RED='#C95143'

class Compact(Case):
    def robot(self,x,y):
        self.rect(x,y+7,30,25,'white',INK,6,2)
        self.line([(x+15,y+7),(x+15,y)],INK,2,False)
        self.ellipse(x+12,y-5,6,6,'white',INK,1.6)
        self.rect(x-5,y+13,5,12,'white',INK,2,1.5)
        self.rect(x+30,y+13,5,12,'white',INK,2,1.5)
        for xx in [x+8,x+21]:self.ellipse(xx,y+15,4,5,INK,'none')
        self.line([(x+10,y+26),(x+20,y+26)],INK,1.5,False)
    def smalltext(self,x,y,w,text,color=INK,size=20,bold=False,align='center'):
        self.txt(x,y,w,28,text,size,bold,color,align)
    def dot(self,x,y,c,filled=True,r=7):
        self.ellipse(x-r,y-r,r*2,r*2,{'#319ED1':'#B7E5F5','#72B747':'#D9EDC7','#B95FAE':'#EFD1EA'}.get(c,'white') if filled else 'white',c,1.8)
    def edge(self,p,q,c,dash=False,sw=3.8):
        ax,ay=p;bx,by=q;l=math.hypot(bx-ax,by-ay);dx,dy=(bx-ax)/l,(by-ay)/l
        self.line([(ax+8*dx,ay+8*dy),(bx-8*dx,by-8*dy)],c,sw,True,dash)
    def cross(self,x,y):
        self.ellipse(x-10,y-10,20,20,'#FDE5DE',RED,1.5)
        self.line([(x-4,y-4),(x+4,y+4)],RED,2.2,False)
        self.line([(x-4,y+4),(x+4,y-4)],RED,2.2,False)
    def check(self,x,y):
        self.ellipse(x-12,y-12,24,24,'#DEF0CB','#527D37',1.5)
        self.line([(x-6,y),(x-1,y+5),(x+7,y-6)],'#527D37',2.6,False)
    def tree(self,top,stage):
        pts={'root':(100,top+78),'admin':(190,top+92),'review':(300,top+76),
             'customers':(425,top+48),'davis':(570,top+19),'lopez':(570,top+83),'edit':(730,top+19),
             'detail':(425,top+137),'author':(570,top+137),'email':(730,top+122),
             'store':(185,top+13),'public':(280,top+5)}
        # D1 was explicitly proposed but never executed; no synthetic search branches.
        self.edge(pts['root'],pts['store'],GRAY,True,2.5)
        self.edge(pts['store'],pts['public'],GRAY,True,2.5)
        for k in ['store','public']:self.dot(*pts[k],GRAY,False)
        self.smalltext(115,top-28,220,'Storefront · untried','#969EA3',17)
        prefix=BLUE if stage==1 else GREEN if stage==2 else '#9FC1D0'
        prior=BLUE if stage==1 else '#BAD3DE'
        for a,b in [('root','admin'),('admin','review')]:self.edge(pts[a],pts[b],prefix)
        for a,b in [('review','customers'),('customers','davis'),('customers','lopez'),('davis','edit')]:self.edge(pts[a],pts[b],prior)
        self.line([(730,top+32),(730,top+58),(645,top+58),(578,top+27)],prior,2,True,True)
        if stage>=2:
            c=GREEN if stage==2 else PURPLE
            for a,b in [('review','detail'),('detail','author'),('author','email')]:self.edge(pts[a],pts[b],c,stage==2)
            for k in ['detail','author','email']:self.dot(*pts[k],c,stage==3)
            self.smalltext(365,top+147,120,'Detail',INK,21,True)
            self.smalltext(505,top+147,130,'Author' if stage==2 else 'Emma Lopez',INK,20,stage==3)
            self.smalltext(675,top+136,110,'Email' if stage==2 else 'Email ✓',c,20,True)
        else:
            self.rect(445,top+132,280,38,'#F1F8FC','none',5)
            self.smalltext(445,top+137,280,'Which Emma wrote it?',INK,21,True)
        for k in ['root','admin','review']:self.dot(*pts[k],prefix,True)
        for k in ['customers','davis','lopez','edit']:self.dot(*pts[k],prior,True)
        self.smalltext(147,top+104,90,'Admin',INK,19)
        self.smalltext(242,top+39,125,'Review 351',INK,21,True)
        self.smalltext(355,top+13,140,'Customers',INK,20,True)
        self.smalltext(510,top-12,120,'Emma Davis','#536A77',18)
        self.smalltext(510,top+91,120,'Emma Lopez','#536A77',18)
        self.smalltext(665,top-12,130,'Inline edit','#536A77',18)
        self.cross(763,top+19)
        if stage==3:self.check(766,top+122)
    def feedback(self,y,s,color,fill):
        self.robot(74,y+6)
        self.rect(126,y,692,45,fill,'none',5)
        self.txt(143,y+4,659,36,s,22,False,color)

f=Compact();W=900;H=1180
# Compact request ribbon with a literal benchmark goal in the source caption.
f.rect(46,25,736,76,'#DCECCB','#4E7836',5,1.6)
f.rect(50,29,736,76,'#DCECCB','#4E7836',5,1.6)
f.rect(54,33,736,76,'#E6F2D8','#4E7836',5,1.6)
f.txt(70,39,704,64,'Find the email of the least satisfied\nOlivia jacket reviewer.',26,True,INK)
f.ellipse(809,43,49,49,BLUE,'none');f.ellipse(826,52,15,15,'white','none');f.rect(819,72,29,13,'white','none',6)
f.smalltext(45,116,810,'WebArena #244 · a single task',INK,20,True)

f.rect(45,158,813,930,'white',INK,13,1.7,True)
rows=[(1,177,'Stalled: two possible authors',BLUE),(2,477,'Revise: keep the known review',GREEN),(3,777,'Resolve: identify the review author',PURPLE)]
for stage,y,title,color in rows:
    f.txt(65,y,710,33,f'{stage}   {title}',24,True,INK)
    f.smalltext(743,y+2,90,['E13–15','D2 → D3','E16–18'][stage-1],'#6C7880',17)
    f.tree(y+65,stage)
    if stage<3:
        f.feedback(y+248,['Name clicks only open an editor.','Inspect the author of review #351.'][stage-1],INK,['#EFF7FB','#F1F7EA'][stage-1])
    else:
        f.feedback(y+248,'Author and email are now linked.',INK,'#F7EFF6')
# Result row + one small original screenshot, replacing three large screenshots.
f.check(70,1134)
f.rect(97,1110,507,50,'#DDEECF','#527D37',7,1.6)
f.txt(111,1115,479,40,'emma.lopez@gmail.com',27,True,'#315526','center')
f.rect(627,1110,230,50,'#DDEECF','#527D37',7,1.6)
f.txt(637,1115,210,40,'Official score: 1',22,True,'#315526','center')
f.smalltext(47,1180,158,'F18 · evidence',INK,18)
f.shot('F18',214,1177,643,66,(320,466,350,43),False)
H=1310
f.txt(45,1253,813,48,'Solid: observed route / evidence · Dashed green: proposed\nFaded blue: retained evidence · Gray: untried route',17,False,'#60717A','center')
d=f.save_case('21-case-compact-rebuild','紧凑分支案例 · 重绘',W,H)
record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
record['mechanism_scope']='Retrospective semantic-route schematic for one archived task. Stage 2 represents D3 proposal at revision 2, before E16–E18. Shared Review 351 evidence was already observed at E5/E6. Nodes are semantic landmarks, not a measured search tree.'
(d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print(d)
