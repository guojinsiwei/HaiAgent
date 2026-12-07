from pathlib import Path
import json, shutil, zipfile
from build_real_case import Case,ROOT,AUDIT,INK,MUTED,ATTEMPT

BLUE='#43A8D1'; GREEN='#78B954'; PURPLE='#BE67AF'; GRAY='#CBD1D3'; DARK='#293D48'

class Vertical(Case):
    def bot(self,x,y,c=DARK):
        self.rect(x,y,36,29,'white',c,6,2)
        self.line([(x+18,y),(x+18,y-10)],c,2,False)
        self.ellipse(x+14,y-16,8,8,'white',c,2)
        self.ellipse(x+8,y+8,5,6,c,'none');self.ellipse(x+23,y+8,5,6,c,'none')
        self.line([(x+10,y+21),(x+26,y+21)],c,2,False)
        self.line([(x-6,y+9),(x-6,y+20)],c,3,False)
        self.line([(x+42,y+9),(x+42,y+20)],c,3,False)
    def person(self,x,y):
        self.ellipse(x,y,58,58,BLUE,'none')
        self.ellipse(x+21,y+10,16,16,'white','none')
        self.rect(x+14,y+31,30,17,'white','none',8)
    def node2(self,x,y,label,c,fill,where='below'):
        self.ellipse(x-10,y-10,20,20,fill,c,2)
        yy=y+17 if where=='below' else y-49
        self.txt(x-99,yy,198,30,label,23,True,c,'center')
    def route(self,y,stage):
        # Abstract only the observed navigation relationships; node spacing is not time.
        p={'admin':(120,y+70),'customers':(310,y+35),'name':(520,y+35),'edit':(730,y+35),'cancel':(960,y+35),
           'marketing':(310,y+145),'reviews':(520,y+145),'detail':(730,y+145),'email':(960,y+145)}
        upper=BLUE if stage==1 else GRAY
        def edge(a,b,c):
            ax,ay=p[a];bx,by=p[b];length=((bx-ax)**2+(by-ay)**2)**.5
            dx,dy=(bx-ax)/length,(by-ay)/length
            self.line([(ax+12*dx,ay+12*dy),(bx-12*dx,by-12*dy)],c,5,True)
        for a,b in [('admin','customers'),('customers','name'),('name','edit'),('edit','cancel')]:
            edge(a,b,upper)
        self.line([(960,y+48),(960,y+82),(520,y+82),(520,y+49)],upper,2,True,True)
        if stage>=2:
            lower=GREEN if stage==2 else '#B3D79E'
            for a,b in [('admin','marketing'),('marketing','reviews')]:edge(a,b,lower)
        if stage==3:
            for a,b in [('reviews','detail'),('detail','email')]:edge(a,b,PURPLE)
        self.node2(*p['admin'],'Admin',DARK,'white','above')
        for key,label in [('customers','Customers'),('name','Name cell'),('edit','Inline edit'),('cancel','Cancel')]:
            self.node2(*p[key],label,upper,'#DDF1FA' if stage==1 else '#F0F2F3','above')
        if stage>=2:
            for key,label in [('marketing','Marketing'),('reviews','All Reviews')]:self.node2(*p[key],label,lower,'#E5F3DB')
        if stage==3:
            for key,label in [('detail','Review #351'),('email','Author email')]:self.node2(*p[key],label,PURPLE,'#F3E2F0')
    def feedback(self,y,text,c,fill):
        self.bot(78,y+13,c)
        self.rect(145,y,975,62,fill,'none',8)
        self.txt(164,y+6,938,50,text,25,True,c)

f=Vertical();W=1200;H=2260
# Layered green request ribbon, matching the visual grammar of the reference.
for dx,dy in [(0,0),(5,5),(10,10)]:f.rect(45+dx,28+dy,1010,128,'#E2F1D3','#527D3D',8,1.8)
f.txt(77,52,956,80,'Find the email of the customer most unhappy\nwith Olivia zip jacket.',32,True,DARK)
f.person(1090,66)
f.txt(55,180,1090,34,'WebArena Verified #244 · one archived task · three observed phases',24,color=MUTED,align='center')
f.rect(45,234,1110,1775,'white',DARK,18,2,True)

for stage,y,title,event,col in [
    (1,260,'Identity unresolved','E13–E15 · repeated interaction',BLUE),
    (2,840,'Revise the information route','E16–E17 · Marketing → All Reviews',GREEN),
    (3,1420,'Resolve identity with direct evidence','E18 · open review #351',PURPLE)]:
    if stage>1:f.line([(70,y-7),(1130,y-7)],GRAY,1.5,False,True)
    f.txt(75,y,1050,44,f'{stage}   {title}',31,True,col)
    f.route(y+80,stage)
    f.txt(80,y+275,1040,32,event,23,color=MUTED)
    if stage==1:
        f.shot('F13',80,y+322,500,164,(170,517,343,131))
        f.txt(635,y+325,470,45,'Emma Davis / Emma Lopez',26,True)
        f.txt(635,y+381,470,90,'Two records match the name.\nThe review author is still unknown.',24,color=MUTED)
        # Feedback is placed in the gap before the next phase.
        f.feedback(y+505,'Monitor: repeated clicks add no identity evidence.',BLUE,'#EAF5FA')
    elif stage==2:
        f.shot('F17',80,y+322,500,164,(504,573,321,145))
        f.txt(635,y+325,470,45,'Review #351 · Emma',26,True)
        f.txt(635,y+381,470,90,'Inspect the review itself\nto link the complaint to its author.',24,color=MUTED)
        f.feedback(y+505,'Planner: follow the review-detail route.',GREEN,'#EFF6E8')
    else:
        f.shot('F18',80,y+322,650,190,(250,397,455,176))
        f.txt(775,y+331,340,150,'Product matches\nAuthor linked\nOne-star review',26,True,PURPLE)

# Adjust phase spacing so feedback bands do not meet dividers or headings.
# Use a clean final answer row with an actual evaluator result.
f.bot(72,2080,DARK)
f.rect(145,2058,760,76,'#E4F1D8','#527D3D',9,2)
f.txt(162,2068,726,55,'emma.lopez@gmail.com',34,True,'#355B25','center')
f.rect(930,2058,225,76,'#E4F1D8','#527D3D',9,2)
f.txt(940,2068,205,55,'Score: 1',29,True,'#355B25','center')
f.txt(55,2187,1090,58,'Observed navigation is simplified; screenshot insets are original evidence.\nColors mark successive phases within one task.',21,color=MUTED,align='center')
d=f.save_case('20-case-vertical-template','参考模板 · 竖向真实案例',W,H)
record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
record['mechanism_scope']='Within-task navigation schematic from the archived case; three phases are not three rollouts. Gray nodes are previously observed branches, not measured search trees.'
(d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print(d)
