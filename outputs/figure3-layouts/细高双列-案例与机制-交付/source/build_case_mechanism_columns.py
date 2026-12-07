from pathlib import Path
import json,math
from build_real_case import Case,ROOT

INK='#243A44'; BLUE='#3F7F9E'; TEAL='#368A7B'; CORAL='#B66A61'; MUTED='#637781'
PB='#EDF5F8'; PG='#EDF6F2'; PC='#FAEFEC'; GRAY='#C8D3D8'; RED='#AA524B'

class Mechanism(Case):
    def t(self,x,y,w,h,s,size=27,color=INK,bold=True,align='left'):
        return self.txt(x,y,w,h,s,size,bold,color,align)
    def box(self,x,y,w,h,s,fill='white',stroke=BLUE,size=26):
        self.rect(x,y,w,h,fill,stroke,8,2.8)
        self.t(x+12,y+5,w-24,h-10,s,size,stroke,True,'center')
    def arr(self,pts,c=BLUE,dash=False):self.line(pts,c,4.5,True,dash)
    def node(self,x,y,c=BLUE):self.ellipse(x-10,y-10,20,20,'white',c,3)
    def checkmark(self,x,y,c=TEAL):
        self.ellipse(x-15,y-15,30,30,'white',c,2.8)
        self.line([(x-8,y),(x-2,y+6),(x+9,y-7)],c,3.5,False)
    def crossmark(self,x,y):
        self.ellipse(x-14,y-14,28,28,'white',RED,2.8)
        self.line([(x-6,y-6),(x+6,y+6)],RED,3.5,False)
        self.line([(x-6,y+6),(x+6,y-6)],RED,3.5,False)
    def heading(self,y,n,left,right,c):
        self.ellipse(65,y+6,38,38,c,'none')
        self.t(65,y+6,38,38,str(n),25,'white',True,'center')
        self.t(115,y,495,52,left,29)
        self.t(755,y,540,52,right,29,c)
        self.arr([(641,y+225),(719,y+225)],c)
    def memory(self,x,y):
        for d in (12,6,0):self.rect(x+d,y-d,440,66,'white',TEAL,6,2.4)
        self.t(x+15,y+10,410,44,'Review #351 + candidate set',25,TEAL,True,'center')

f=Mechanism();W=1360;H=2260
for dx,dy in [(0,0),(5,5)]:f.rect(40+dx,25+dy,1270,118,PB,BLUE,7,2.4)
f.t(67,42,1216,82,'Find the email of the customer most unhappy\nwith Olivia zip jacket.',33)
f.t(40,153,1280,35,'WebArena Verified #244 · archived task',23,MUTED,True,'center')
f.t(65,201,540,44,'CASE · WHAT HAPPENED',29,INK)
f.t(755,201,540,44,'MECHANISM · AT WORK',29,INK)
for x in (40,730):f.rect(x,252,590,1940,'white',INK,13,2.7,True)
for y in (730,1210,1690):
    for x in (62,752):f.line([(x,y),(x+546,y)],GRAY,2.3,False,True)

# 1. Observed candidate set -> explicitly retained unknown.
y=275;f.heading(y,1,'Two Emma candidates','Semantic state',BLUE)
f.box(140,y+85,380,57,'Review #351 · Emma',PB,BLUE,26)
f.arr([(290,y+144),(185,y+192)],BLUE);f.arr([(365,y+144),(470,y+192)],BLUE)
f.node(180,y+201);f.node(475,y+201)
f.t(70,y+220,225,38,'Emma Davis',26,BLUE,True,'center')
f.t(365,y+220,240,38,'Emma Lopez',26,BLUE,True,'center')
f.shot('F13',70,y+275,530,126,(170,561,343,86),False)
f.t(70,y+409,530,32,'F13 · Which Emma wrote the review?',23,MUTED,True,'center')

f.box(760,y+86,530,133,'Known: review #351\nKnown: nickname Emma',PB,BLUE,26)
f.arr([(1025,y+224),(1025,y+263)],BLUE)
f.rect(760,y+275,530,92,'white',BLUE,8,2.8,True)
f.t(778,y+288,494,64,'Unknown: author identity ?',29,BLUE,True,'center')
f.t(760,y+390,530,56,'Keep facts and unknowns separate.',25,INK,True,'center')

# 2. Action-outcome mismatch -> monitor diagnoses lack of progress.
y=755;f.heading(y,2,'Name clicks repeat','Progress monitoring',BLUE)
f.arr([(126,y+186),(258,y+170)],BLUE)
f.arr([(281,y+164),(429,y+113)],BLUE)
f.arr([(281,y+173),(429,y+255)],BLUE)
f.arr([(450,y+116),(544,y+164)],BLUE)
f.arr([(555,y+158),(555,y+80),(440,y+80),(440,y+98)],BLUE,True)
for x,yy in [(115,188),(270,168),(440,110),(440,260),(555,170)]:f.node(x,y+yy,BLUE)
f.t(65,y+209,180,34,'Review 351',23,BLUE,True,'center')
f.t(175,y+101,170,34,'Customers',23,BLUE,True,'center')
f.t(350,y+39,190,34,'Emma Davis',23,BLUE,True,'center')
f.t(337,y+278,230,34,'Emma Lopez',23,BLUE,True,'center')
f.t(446,y+190,160,34,'Inline edit',23,BLUE,True,'center')
f.t(512,y+99,90,28,'cancel',20,BLUE,True,'center')
f.crossmark(599,y+169)
f.t(70,y+318,530,34,'E13–E15 · no new identity evidence',24,MUTED,True,'center')
f.box(70,y+373,530,58,'Author remains unresolved',PB,BLUE,27)

f.box(760,y+90,244,100,'Before\nauthor = ?',PB,BLUE,25)
f.box(1046,y+90,244,100,'After\nauthor = ?',PB,BLUE,25)
f.arr([(1009,y+140),(1040,y+140)],BLUE)
f.arr([(1025,y+213),(1025,y+244)],BLUE)
f.box(760,y+256,530,71,'No new identity evidence',PB,BLUE,28)
f.arr([(1025,y+334),(1025,y+365)],BLUE)
f.box(760,y+377,530,57,'Trigger route revision','white',BLUE,26)

# 3. Executed path in the case; memory-guided change of mechanism on the right.
y=1235;f.heading(y,3,'Return to review #351','Memory-guided replanning',TEAL)
f.line([(127,y+163),(289,y+99),(469,y+99)],GRAY,4.5,True)
f.arr([(127,y+170),(289,y+246),(479,y+246)],TEAL)
for x,yy,c in [(115,165,TEAL),(300,95,GRAY),(480,95,GRAY),(300,250,TEAL),(490,250,TEAL)]:f.node(x,y+yy,c)
f.t(65,y+190,110,60,'Review\n351',24,TEAL,True,'center')
f.t(220,y+53,170,35,'Customers',23,MUTED,True,'center')
f.t(400,y+115,180,35,'Name cell',23,MUTED,True,'center')
f.crossmark(535,y+95)
f.t(230,y+270,140,35,'Detail',25,TEAL,True,'center')
f.t(405,y+270,190,35,'Author',25,TEAL,True,'center')
f.t(70,y+350,530,65,'Marketing → All Reviews → Edit #351\nE16 → E17 → E18',24,TEAL,True,'center')
f.t(70,y+420,530,31,'The Olivia filter is retained.',23,MUTED,True,'center')

f.memory(795,y+92)
f.t(760,y+171,530,31,'Task-local findings · M2 / M3 / M5',22,MUTED,True,'center')
f.arr([(1025,y+211),(1025,y+227),(835,y+227),(835,y+298)],TEAL)
f.node(835,y+310,TEAL)
f.t(753,y+332,170,38,'Review 351',24,TEAL,True,'center')
f.line([(846,y+304),(1129,y+263)],GRAY,4,True)
f.line([(846,y+316),(1129,y+345)],TEAL,4.5,True,True)
f.node(1140,y+261,BLUE);f.node(1140,y+347,TEAL)
f.t(1020,y+218,260,35,'Name-cell route',23,MUTED,True,'center')
f.crossmark(1264,y+261)
f.t(1020,y+365,260,35,'Review detail',25,TEAL,True,'center')
f.t(760,y+414,530,32,'Retain evidence; revise the branch.',23,INK,True,'center')

# 4. Direct visible evidence supports completion; no invented Critic invocation.
y=1715;f.heading(y,4,'Confirm the author','Evidence-grounded completion',CORAL)
f.shot('F18',70,y+92,530,220,(250,397,455,176),False)
f.t(70,y+327,530,31,'F18 · product, rating and author',23,MUTED,True,'center')
f.box(70,y+373,530,60,'emma.lopez@gmail.com',PC,CORAL,28)
f.t(70,y+437,530,32,'Official score: 1',25,CORAL,True,'center')

for i,s in enumerate(['Product matches the goal','One-star review','Author → email']):
    yy=y+93+i*83
    f.checkmark(785,yy+28,CORAL)
    f.box(820,yy,470,57,s,PC,CORAL,25)
f.arr([(1055,y+321),(1055,y+357)],CORAL)
f.box(760,y+369,530,80,'Visible evidence supports\nthe returned answer',PC,CORAL,27)

f.t(40,2200,1280,57,'Left: archived observations and actions. Right: the corresponding mechanism.\nDashed route: proposed revision · Dashed loop: repeated interaction.',22,MUTED,True,'center')
d=f.save_case('24-case-mechanism-tall','细高双列 · 案例与机制逐段对应',W,H)
record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
record['mechanism_scope']='Four aligned case/mechanism rows: converter semantic facts and unknowns; visual_monitor_stalled; D3 memory_use apply M2/M3/M5 with replanning; F18 visible evidence and accepted final answer. No assertion that Critic ran in this archived case.'
(d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print(d)
