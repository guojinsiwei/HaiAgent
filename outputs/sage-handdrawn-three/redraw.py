from design import D
from engine import *
from PIL import ImageFont

NAMES=['参考标准三联总览','执行与进化双泳道','中心工作流与机制展开','四象限协同架构','任务闭环与进化时间轴','视觉语义控制三层架构','主流程与三机制透视','证据汇聚与双向更新','嵌套双时间尺度系统','训练进化与冻结测试']

class Paper(D):
    def __init__(self,n):
        self.num=n;self.title=NAMES[n-1];self.ref=0;self.items=[];self.notes=[]
        self.ink='#19313F';self.soft='#536873'
        self.b='#41657D';self.g='#4E785D';self.o='#B47C5B';self.p='#587C8B'
        self.pb='#E5EDF6';self.pg='#E5EEDC';self.po='#FBEADF';self.pp='#F7F3DF'
        self.text(40,20,2320,65,'SAGE: Semantic Exploration with Evolving Agent Workflows',42,self.ink,True,'center')
    def t(self,x,y,w,h,s,fs=27,bold=False,c=None,align='center'):
        return self.text(x,y,w,h,s,fs,c or self.ink,bold,align)
    def panel2(self,x,y,w,h,title,fill=None):
        self.rect(x,y,w,h,fill or self.pg,'none',20)
        self.t(x+20,y+10,w-40,60,title,32,True)
    def box2(self,x,y,w,h,title,body='',fill='white',c=None):
        self.rect(x,y,w,h,fill,c or '#8C9C96',10,sw=2)
        self.t(x+14,y+12,w-28,43,title,28,True)
        if body:self.t(x+18,y+64,w-36,h-77,body,25)
    def arrow(self,p,c=None,dash=False):self.line(p,c or self.g,3,dash)
    def screen_icon(self,x,y,s=80):
        self.rect(x,y,s,s*.68,'#F1F6FA',self.b,4,sw=2.4)
        self.rect(x+s*.1,y+s*.12,s*.2,s*.43,'#BED6E9','none',0)
        self.rect(x+s*.4,y+s*.12,s*.48,s*.09,'#D0E2C7','none',0)
        for yy in [.31,.44,.55]:self.line([(x+s*.4,y+s*yy),(x+s*.86,y+s*yy)],'#88A0AD',2,arrow=False)
        self.line([(x+s*.5,y+s*.68),(x+s*.5,y+s*.83)],self.b,3,arrow=False)
        self.line([(x+s*.28,y+s*.83),(x+s*.72,y+s*.83)],self.b,3,arrow=False)
    def glass(self,x,y,s=78):
        self.ellipse(x,y,s*.67,s*.67,'#FFF5DA',self.b,2.6)
        self.line([(x+s*.56,y+s*.57),(x+s*.95,y+s*.96)],self.b,7,arrow=False)
        self.line([(x+s*.2,y+s*.33),(x+s*.46,y+s*.33)],'#86A0A9',2.5,arrow=False)
    def note(self,s='Solid: task interaction and evidence    Dashed: training-time transfer    Base LLM weights remain fixed'):
        self.t(40,1337,2320,30,s,23,c=self.soft)
        self.t(40,1368,2320,27,'Illustrative graph glyphs: C = Converter, P = Planner, M = Monitor, S = Solver; roles and branches are conditional.',21,c=self.soft)
    def smallgraph(self,x,y,w=240,h=140,new=False):
        pts=[(x+18,y+h/2),(x+w*.45,y+15),(x+w-18,y+h/2),(x+w*.45,y+h-15)]
        for a,b in [(0,1),(1,2),(0,3),(3,2)]+([(1,3)] if new else []):
            ax,ay=pts[a];bx,by=pts[b];length=math.hypot(bx-ax,by-ay);ux=(bx-ax)/length;uy=(by-ay)/length
            self.line([(ax+18*ux,ay+18*uy),(bx-18*ux,by-18*uy)],self.o if (a,b)==(1,3) else '#829D8B',2.7,arrow=(a,b)==(1,3))
        for (xx,yy),s in zip(pts,['C','P','S','M']):
            self.ellipse(xx-17,yy-17,34,34,'#EDF4EA',self.b,2.3);self.t(xx-16,yy-17,32,34,s,24,True)
    def source(self,x,y,w,h,horizontal=False):
        self.panel2(x,y,w,h,'Task & workflow',self.po)
        if horizontal:
            cw=(w-90)/4
            for i,(a,b,ic) in enumerate([('Task instruction','Goal and constraints','goal'),('Visual observation','Current GUI screenshot','convert'),('Active graph Gₖ','Fixed within this task','graph'),('Frozen base LLM','Shared by every role','freeze')]):
                xx=x+20+i*(cw+16);self.box2(xx,y+77,cw,h-97,a,b,'#FFFDF9')
                self.arrow([(xx+cw/2,y+h),(xx+cw/2,y+h+30)],self.o)
            return
        gap=22;hh=(h-100-3*gap)/4
        for i,(a,b) in enumerate([('Task instruction','Goal + constraints'),('GUI screenshot','Current visible\nobservation'),('Active role graph','Conditional roles'),('Frozen base LLM','Shared by all roles')]):
            yy=y+78+i*(hh+gap);self.box2(x+23,yy,w-46,hh,a,'','#FFFDF9')
            if i==1:
                self.browser(x+50,yy+65,w-100,max(65,hh-130))
            elif i==2:
                self.smallgraph(x+45,yy+65,w-90,max(60,hh-120));self.t(x+30,yy+hh-40,w-60,30,b,22)
            else:
                self.icon('goal' if i==0 else 'freeze',x+40,yy+70,55,self.b)
                self.t(x+105,yy+68,w-145,hh-80,b,25)
            if i==0:self.arrow([(x+w/2,yy+hh),(x+w/2,yy+hh+gap-3)],self.o)
    def interaction(self,x,y,w,h,title='Graph-controlled GUI interaction'):
        self.rect(x,y,w,h,'#FFFFFF','#7C9380',12,sw=2.2)
        self.t(x+12,y+12,w-24,46,title,31,True)
        if w<800 and h>=400:
            # Narrow panels use a four-corner cycle; labels never compete in one row.
            pts=[(x+w*.24,y+100),(x+w*.76,y+100),(x+w*.76,y+h-145),(x+w*.24,y+h-145)]
            for (cx,cy),(lab,ic) in zip(pts,[('Agent','robot'),('GUI action','cursor'),('Environment','screen'),('Observation','glass')]):
                if ic=='screen':self.screen_icon(cx-32,cy,64)
                elif ic=='glass':self.glass(cx-30,cy,60)
                else:self.icon(ic,cx-30,cy,60,self.b)
                self.t(cx-115,cy+68,230,40,lab,27,True)
            self.arrow([(pts[0][0]+48,pts[0][1]+30),(pts[1][0]-48,pts[1][1]+30)])
            self.arrow([(pts[1][0]+100,pts[1][1]+30),(x+w-20,pts[1][1]+30),(x+w-20,pts[2][1]+30),(pts[2][0]+48,pts[2][1]+30)])
            self.arrow([(pts[2][0]-48,pts[2][1]+30),(pts[3][0]+48,pts[3][1]+30)])
            self.arrow([(pts[3][0]-48,pts[3][1]+30),(x+20,pts[3][1]+30),(x+20,pts[0][1]+30),(pts[0][0]-48,pts[0][1]+30)])
            return
        step=(w-70)/4;cy=y+85;sy=max(52,min(78,h-175))
        for i,(label,ic) in enumerate([('Agent','robot'),('GUI action','cursor'),('Environment','convert'),('Observation','monitor')]):
            if w<800:label=['Agent','Action','GUI','Observe'][i]
            cx=x+35+(i+.5)*step
            if i==2:self.screen_icon(cx-sy/2,cy,sy)
            elif i==3:self.glass(cx-sy/2,cy,sy)
            else:self.icon(ic,cx-sy/2,cy,sy,self.b)
            self.t(cx-step/2,cy+sy+12,step,40,label,27,True)
            if i<3:self.arrow([(cx+sy*.7,cy+sy/2),(cx+step-sy*.7,cy+sy/2)])
        first=x+35+step/2;last=x+35+3.5*step
        self.arrow([(last+sy*.7,cy+sy/2),(x+w-22,cy+sy/2),(x+w-22,y+h-22),(x+22,y+h-22),(x+22,cy+sy/2),(first-sy*.7,cy+sy/2)])
        self.t(x+w-260,y+h-55,220,28,'Visual feedback',21,c=self.g)
        if h>360:
            self.box2(x+50,y+285,w-100,h-345,'Recorded interaction','Before screenshot → action → after screenshot',self.pb)
    def semantic(self,x,y,w,h):
        if h<330:
            self.box2(x,y,w,h,'Semantic state','Converter\nVisible facts · changes\nUnknowns + source steps','#F3F7FC','#8EA8B7');return
        self.box2(x,y,w,h,'Semantic state','','#F3F7FC','#8EA8B7')
        self.icon('convert',x+18,y+65,57,self.b)
        self.t(x+88,y+65,w-105,45,'Converter',27,True,self.b,'left')
        self.t(x+20,y+118,w-40,h-135,'App / page / target object\nVisible facts and units\nObserved changes Δₜ\nUnknown conditions\nSource-linked segments Σₜ',25,align='left')
    def route(self,x,y,w,h):
        if h<330:
            self.box2(x,y,w,h,'Route revision','Planner: hypothesis + progress signal\nA: refuted premise → revise\nB: supported route → GUI action\nReconsider when expected progress fails','#F4F8F1','#91A88C');return
        self.box2(x,y,w,h,'Evidence-guided route revision','','#F4F8F1','#91A88C')
        self.t(x+22,y+60,w-44,40,'Hypothesis · mechanism · scope',25,True,self.g)
        self.ellipse(x+27,y+124,20,20,self.pg,self.b,2)
        self.arrow([(x+47,y+134),(x+80,y+108),(x+102,y+108)],self.o)
        self.arrow([(x+47,y+134),(x+80,y+174),(x+102,y+174)],self.g)
        self.t(x+112,y+85,w-135,48,'A  Refuted premise → revise',26,c=self.o,align='left')
        self.t(x+112,y+151,w-135,48,'B  Supported route → act',26,True,self.g,'left')
        self.t(x+23,y+215,w-46,h-232,'Planned steps · expected progress\nConditions for reconsidering the route\nPreserve valid completed subgoals',24)
    def progress(self,x,y,w,h):
        if h<330:
            self.box2(x,y,w,h,'Check evidence','Monitor / Critic\nProgress · stalled · uncertain\nMissing evidence → inspect\nExecution issue → recover','#FFFCED','#AAA37A');return
        self.box2(x,y,w,h,'Evidence','','#FFFCED','#AAA37A')
        self.t(x+16,y+65,w-32,45,'Monitor / Critic',27,True,self.g)
        self.t(x+20,y+120,w-40,h-135,'Progress · stalled · uncertain\nCompare goals with visual evidence\nMissing evidence → GUI check\nExecution issue → recovery',25)
    def memory(self,x,y,w,h):
        self.rect(x,y,w,h,'#F7F8ED','#9AA98D',10,sw=2)
        self.icon('records',x+20,y+20,62,self.g)
        self.t(x+100,y+15,w-120,44,'Task-local conditional experience',29,True,align='left')
        self.t(x+100,y+65,w-120,36,'condition · lesson · avoid_when · source_steps',25,align='left')
        if h>130:self.t(x+25,y+113,w-50,h-125,'Executed-step evidence • Recheck applicability • Reset at each new task',23,c=self.g)
    def reasoning(self,x,y,w,h,title='Inside the agent: semantic exploration'):
        if h<600:
            self.panel2(x,y,w,h,title,self.pp)
            yy=y+78;hh=h-100;ww=(w-80)/3
            self.box2(x+20,yy,ww,hh,'Converter → Planner','Facts · changes · unknowns\nHypothesis + progress signal\nRefuted premise → revise',self.pb)
            self.box2(x+40+ww,yy,ww,hh,'Monitor / Critic','Progress · stalled · uncertain\nMissing evidence → GUI check\nRecovery → re-observe','#F4F8EF')
            self.box2(x+60+2*ww,yy,ww,hh,'Task-local experience','condition · lesson · avoid_when\nsource_steps: executed evidence\nReset at each new task','#FFFCED')
            self.arrow([(x+20+ww,yy+hh*.65),(x+40+ww,yy+hh*.65)])
            self.arrow([(x+40+2*ww,yy+hh*.65),(x+60+2*ww,yy+hh*.65)])
            return
        self.panel2(x,y,w,h,title,self.pp)
        yy=y+82;mh=165;ch=h-82-mh-56;gap=26
        widths=[w*.27,w*.43,w*.30-4*gap];xx=x+22
        self.semantic(xx,yy,widths[0],ch);rx=xx+widths[0]+gap
        self.route(rx,yy,widths[1],ch);px=rx+widths[1]+gap
        self.progress(px,yy,widths[2],ch)
        self.arrow([(xx+widths[0],yy+ch/2),(rx,yy+ch/2)])
        self.arrow([(px,yy+ch/2),(rx+widths[1],yy+ch/2)])
        my=y+h-mh-22;self.memory(x+22,my,w-44,mh)
        self.arrow([(px+widths[2]/2,yy+ch),(px+widths[2]/2,my)])
        self.arrow([(rx+widths[1]/2,my),(rx+widths[1]/2,yy+ch)])
    def propose(self,x,y,w,h):
        if h<260:
            self.box2(x,y,w,h,'1  Revise graph','','#FFFCED','#8EA1AE')
            if h<170:
                self.t(x+20,y+58,w-40,h-70,'Parent Gₖ → candidate G′ₖ\nRoles · gates · information flow',24);return
            gw=min(150,(w-90)/2);gh=h-115
            self.smallgraph(x+22,y+62,gw,gh);self.smallgraph(x+w-gw-22,y+62,gw,gh,True)
            self.arrow([(x+gw+40,y+62+gh/2),(x+w-gw-40,y+62+gh/2)],self.p)
            self.t(x+10,y+h-36,w-20,30,'Roles · gates · information flow',23);return
        self.box2(x,y,w,h,'1  Revise the workflow','','#FFFCED','#8EA1AE')
        gw=min(240,(w-110)/2);gy=y+75;gh=min(135,h-143)
        self.smallgraph(x+22,gy,gw,gh);self.smallgraph(x+w-gw-22,gy,gw,gh,True)
        self.arrow([(x+gw+40,gy+gh/2),(x+w-gw-40,gy+gh/2)],self.p)
        self.t(x+15,y+h-49,w-30,38,'Roles · gates · information flow',25)
    def paired(self,x,y,w,h):
        if h<400 or w<500:
            self.box2(x,y,w,h,'2  Paired verification','','#FFFCED','#8EA1AE')
            self.t(x+15,y+56,w-30,40,'Same screenshot + decision prefix',23)
            yy=y+(120 if h>=250 else 100);bh=max(40,h-(168 if h>=250 else 148));bw=(w-65)/2
            if h>=250:
                self.arrow([(x+w/2,y+96),(x+w/2,y+109),(x+20+bw/2,y+109),(x+20+bw/2,yy)],self.p)
                self.arrow([(x+w/2,y+109),(x+45+bw*1.5,y+109),(x+45+bw*1.5,yy)],self.p)
            self.rect(x+20,yy,bw,bh,'#E8F0E5','#8FA48D',8)
            self.rect(x+45+bw,yy,bw,bh,self.po,'#B59B88',8)
            if bh<65:
                self.t(x+25,yy+3,bw-10,bh-6,'Parent → action',23)
                self.t(x+50+bw,yy+3,bw-10,bh-6,'Candidate → action',23)
            else:
                self.t(x+25,yy+3,bw-10,bh-6,'Parent Gₖ\n→ first action',23)
                self.t(x+50+bw,yy+3,bw-10,bh-6,'Candidate G′ₖ\n→ first action',23)
            self.t(x+15,y+h-42,w-30,34,'Executability only · zero GUI rollout',23);return
        self.box2(x,y,w,h,'2  Paired real-fragment verification','','#FFFCED','#8EA1AE')
        ix=x+20;iy=y+76;iw=w*.34;ih=h-143
        self.box2(ix,iy,iw,ih,'Same context','Screenshot +\ndecision prefix',self.pb,'#9EAFBB')
        bx=ix+iw+70;bw=x+w-20-bx;bh=(ih-24)/2
        self.box2(bx,iy,bw,bh,'Parent Gₖ','→ first action request','#E8F0E5')
        self.box2(bx,iy+bh+24,bw,bh,'Candidate G′ₖ','→ first action request',self.po)
        self.arrow([(ix+iw,iy+ih*.32),(bx,iy+bh/2)],self.p)
        self.arrow([(ix+iw,iy+ih*.68),(bx,iy+bh*1.5+24)],self.p)
        self.t(x+15,y+h-52,w-30,42,'Protocol / executability check · zero GUI rollout',24)
    def release(self,x,y,w,h):
        if h<140:
            self.box2(x,y,w,h,'3  Adopt / retain','Bind graph at next task','#F3F7EB','#8EA1AE');return
        self.box2(x,y,w,h,'3  Adopt / retain','Next-task boundary\nFinal graph frozen for testing','#F3F7EB','#8EA1AE')
    def evolution(self,x,y,w,h,horizontal=False):
        self.panel2(x,y,w,h,'Training trajectories → workflow evolution' if horizontal else 'Workflow evolution',self.pb)
        if not horizontal and h<900:
            self.t(x+15,y+62,w-30,40,'Completed trajectories → candidate graph',23)
            yy=y+105;ph=135;vh=220;rh=h-105-ph-vh-40
            self.propose(x+20,yy,w-40,ph);self.paired(x+20,yy+ph+15,w-40,vh);self.release(x+20,yy+ph+vh+30,w-40,rh)
            return
        if horizontal:
            a=w*.29;b=w*.44;c=w-a-b-88;yy=y+78;hh=h-100
            self.propose(x+20,yy,a,hh);self.paired(x+40+a,yy,b,hh);self.release(x+60+a+b,yy,c,hh)
            self.arrow([(x+20+a,yy+hh/2),(x+40+a,yy+hh/2)],self.p)
            self.arrow([(x+40+a+b,yy+hh/2),(x+60+a+b,yy+hh/2)],self.p)
        else:
            self.box2(x+25,y+82,w-50,130,'Completed training trajectories','Real observations, actions and feedback','#FFFCED')
            hh=h-282;ph=hh*.31;vh=hh*.47;rh=hh*.22;yy=y+238
            self.propose(x+25,yy,w-50,ph)
            self.arrow([(x+w/2,y+212),(x+w/2,yy)],self.p)
            self.paired(x+25,yy+ph+24,w-50,vh)
            self.arrow([(x+w/2,yy+ph),(x+w/2,yy+ph+24)],self.p)
            self.release(x+25,yy+ph+vh+48,w-50,rh)
            self.arrow([(x+w/2,yy+ph+vh+24),(x+w/2,yy+ph+vh+48)],self.p)
    def compact_input(self,x,y,w):
        self.rect(x,y,w,95,self.po,'none',12)
        self.icon('goal',x+15,y+20,52,self.b)
        self.t(x+80,y+10,w-100,35,'Task goal + current GUI screenshot',28,True)
        self.t(x+80,y+48,w-100,35,'Active Gₖ fixed within task · shared frozen LLM',24)
    def activegraph(self,x,y,w,h):
        if h<600:
            self.panel2(x,y,w,h,'Conditional role workflow Gₖ',self.pg)
            step=(w-60)/4
            for i,(role,ic) in enumerate([('Converter','convert'),('Planner','plan'),('Solver','robot'),('Monitor','monitor')]):
                cx=x+30+(i+.5)*step;self.icon(ic,cx-29,y+90,58,self.b);self.t(cx-step/2,y+160,step,40,role,27,True)
                if i<3:self.arrow([(cx+45,y+120),(cx+step-45,y+120)])
            self.box2(x+25,y+225,w-50,h-250,'Critic · evidence retrieval · recovery','Route hypothesis + expected progress\nMissing evidence → GUI check → re-evaluate','#FFFCED')
            return
        self.panel2(x,y,w,h,'Conditional role workflow Gₖ',self.pg)
        # Explicit semantic-role communication, with recovery/evidence branches.
        pts=[(x+w*.2,y+145),(x+w*.68,y+145),(x+w*.68,y+h*.53),(x+w*.2,y+h*.53)]
        for i,(a,ic) in enumerate([('Converter','convert'),('Planner','plan'),('Solver','robot'),('Monitor','monitor')]):
            xx,yy=pts[i];self.icon(ic,xx-32,yy-30,64,self.b);self.t(xx-125,yy+45,250,40,a,28,True)
        for a,b in [(0,1),(1,2),(2,3),(3,0)]:
            ax,ay=pts[a];bx,by=pts[b]
            if ay==by:self.arrow([(ax+50*(1 if bx>ax else -1),ay),(bx-50*(1 if bx>ax else -1),by)])
            else:self.arrow([(ax,ay+100*(1 if by>ay else -1)),(bx,by-45*(1 if by>ay else -1))])
        yy=y+h-150
        self.box2(x+25,yy,w-50,125,'Critic and recovery branches','Missing evidence → inspect GUI • Completion → verify','#FFFCED')
        self.t(x+20,y+h*.53+110,w-40,48,'Shared state · conditional gates · bounded loops',24,c=self.g)

def layout(n):
    f=Paper(n)
    if n==1:
        f.source(25,110,365,1180)
        f.panel2(415,110,1190,1180,'Task-local semantic exploration')
        f.interaction(440,195,1140,310)
        f.reasoning(440,545,1140,720)
        f.evolution(1630,110,745,1180)
        f.arrow([(390,390),(415,390),(415,350),(440,350)])
        f.arrow([(367,900),(428,900),(428,465),(440,465)],f.p,True)
        f.arrow([(1605,450),(1618,450),(1618,257),(1655,257)],f.p,True)
        f.arrow([(2000,1290),(2000,1320),(12,1320),(12,850),(48,850)],f.g)
    elif n==2:
        f.compact_input(30,110,2340)
        f.panel2(30,225,2340,610,'A  Task execution under a fixed workflow',f.pg)
        f.interaction(55,310,790,490)
        f.reasoning(870,310,1475,490,'Semantic state, route revision and local evidence')
        f.arrow([(845,555),(870,555)])
        f.evolution(30,865,2340,455,True)
        f.arrow([(2310,835),(2310,850),(65,850),(65,943)],f.p,True)
        f.arrow([(2330,1280),(2390,1280),(2390,215),(2200,215),(2200,225)],f.p,True)
    elif n==3:
        f.compact_input(30,110,1470)
        f.semantic(30,230,420,475)
        f.activegraph(485,230,1015,475)
        f.arrow([(450,450),(485,450)])
        f.interaction(30,735,1470,280)
        f.memory(30,1040,1470,250)
        f.arrow([(800,1015),(800,1040)])
        f.arrow([(1480,1120),(1518,1120),(1518,530),(1500,530)],f.o)
        f.evolution(1545,110,825,1180)
        f.arrow([(1500,870),(1530,870),(1530,257),(1570,257)],f.p,True)
        f.arrow([(1920,1290),(1920,1320),(1520,1320),(1520,215),(1000,215),(1000,230)],f.p,True)
        # Route semantics explicitly expanded as a central inset.
        # Route details are carried by the next interaction and local-evidence panels.
    elif n==4:
        f.panel2(30,110,1120,550,'A  Observation and semantic abstraction',f.pb)
        f.compact_input(55,192,1070)
        f.interaction(55,315,590,320)
        f.semantic(675,315,450,320)
        f.arrow([(645,475),(675,475)])
        f.panel2(1190,110,1180,550,'B  Route exploration with task-local experience',f.pg)
        f.route(1215,192,690,290);f.progress(1930,192,415,290);f.memory(1215,505,1130,130)
        f.arrow([(1930,337),(1905,337)])
        f.arrow([(1540,505),(1540,482)])
        f.activegraph(30,700,780,590)
        f.evolution(850,700,1520,590,True)
        f.arrow([(1150,385),(1190,385)])
        f.arrow([(1780,660),(1780,680),(420,680),(420,700)])
        f.arrow([(810,1000),(850,1000)],f.p,True)
        f.arrow([(2350,1240),(2390,1240),(2390,1320),(410,1320),(410,1290)],f.p,True)
    elif n==5:
        f.compact_input(700,110,1000)
        f.semantic(30,235,500,450);f.route(670,235,1060,450);f.progress(1870,235,500,450)
        f.arrow([(530,455),(670,455)]);f.arrow([(1870,455),(1730,455)])
        f.interaction(30,725,1100,270)
        f.memory(1210,725,1160,270)
        f.arrow([(2370,610),(2390,610),(2390,850),(2370,850)],f.o)
        f.arrow([(1780,725),(1780,705),(1200,705),(1200,685)],f.o)
        f.arrow([(670,600),(580,600),(580,725)])
        f.evolution(30,1030,2340,290,True)
        f.arrow([(1130,860),(1170,860),(1170,1012),(180,1012),(180,1108)],f.p,True)
        f.arrow([(2350,1280),(2385,1280),(2385,215),(1200,215),(1200,235)],f.p,True)
    elif n==6:
        f.source(30,110,390,1180)
        f.panel2(450,110,1190,1180,'Visual evidence → semantics → action',f.pg)
        f.semantic(475,195,470,365);f.route(975,195,640,365)
        f.arrow([(945,375),(975,375)])
        f.memory(475,590,1140,165)
        f.arrow([(1290,590),(1290,560)],f.o)
        f.progress(475,785,470,480);f.interaction(975,785,640,480)
        f.arrow([(975,1040),(945,1040)],f.o)
        f.arrow([(710,785),(710,755)],f.o)
        f.arrow([(1350,560),(1630,560),(1630,790),(1510,790)])
        f.evolution(1670,110,700,1180)
        f.arrow([(397,600),(435,600),(435,375),(475,375)])
        f.arrow([(1640,1070),(1655,1070),(1655,257),(1695,257)],f.p,True)
        f.arrow([(2000,1290),(2000,1320),(12,1320),(12,900),(53,900)],f.p,True)
    elif n==7:
        f.source(30,110,2340,225,True)
        f.interaction(30,365,2340,275,'One interaction under the current conditional workflow')
        f.panel2(30,675,730,615,'1  Semantic exploration',f.pg)
        f.route(55,750,680,345)
        f.box2(55,1120,680,145,'Converter → Planner','Visible facts · changes · unknowns → route',f.pb)
        f.panel2(800,675,730,615,'2  Evidence and recovery',f.pp)
        f.progress(825,750,680,310);f.memory(825,1085,680,180)
        f.evolution(1570,675,800,615)
        f.arrow([(760,930),(800,930)],f.o)
        f.arrow([(1530,930),(1570,930)],f.p,True)
        f.arrow([(2300,1290),(2388,1290),(2388,350),(1450,350),(1450,335)],f.p,True)
    elif n==8:
        f.compact_input(30,110,2340)
        f.semantic(30,240,480,400);f.progress(1890,240,480,400)
        f.activegraph(550,240,1300,400)
        f.arrow([(510,440),(550,440)]);f.arrow([(1890,440),(1850,440)],f.o)
        f.route(30,680,1000,350);f.memory(30,1055,1000,235)
        f.arrow([(530,1055),(530,1030)],f.o)
        f.interaction(1070,680,1300,260)
        f.arrow([(1200,640),(1200,680)])
        f.arrow([(1070,810),(1030,810)],f.o)
        f.evolution(1070,975,1300,315,True)
        f.arrow([(2200,940),(2200,960),(1100,960),(1100,1053)],f.p,True)
        f.arrow([(2360,1230),(2390,1230),(2390,220),(1200,220),(1200,240)],f.p,True)
    elif n==9:
        f.panel2(30,110,2340,1210,'Outer loop: revise the workflow between training tasks',f.pb)
        f.evolution(55,185,2290,370,True)
        f.panel2(90,600,2220,680,'Inner loop: revise routes and evidence within the current task',f.pg)
        f.compact_input(115,680,680)
        f.interaction(115,800,680,450)
        f.reasoning(830,680,1455,570)
        f.arrow([(795,1020),(830,1020)])
        f.arrow([(2330,480),(2355,480),(2355,580),(1200,580),(1200,600)],f.p,True)
        f.arrow([(90,1025),(65,1025),(65,535),(90,535)],f.p,True)
    else:
        f.panel2(30,110,1770,1180,'Training: semantic exploration and workflow evolution',f.pg)
        f.compact_input(55,195,1720)
        f.interaction(55,315,1720,260)
        f.reasoning(55,600,1720,360,'Evidence-guided route revision inside the agent')
        f.evolution(55,985,1720,280,True)
        f.panel2(1835,110,535,1180,'Freeze and test',f.pb)
        f.icon('freeze',2040,210,100,f.b)
        f.box2(1860,345,485,245,'Final workflow G*','Freeze roles, gates\nand information flow','#F7F9FC')
        # Final graph is represented by the frozen role/gate contract above.
        f.box2(1860,640,485,260,'Held-out test task','Task goal + screenshot\nTask-local route revision\nTask-local experience reset','#FFFCEF')
        f.box2(1860,950,485,260,'Evaluation','GUI execution + feedback\nOfficial task scoring\nNo workflow learning','#F5F9F1')
        f.arrow([(2100,590),(2100,640)]);f.arrow([(2100,900),(2100,950)])
        f.arrow([(1800,1130),(1818,1130),(1818,460),(1860,460)],f.p,True)
    f.note()
    return f

def fit_and_export():
    mx=ET.Element('mxfile',host='app.diagrams.net',type='device');qa=[]
    for n in range(1,11):
        f=layout(n);warnings=[]
        for o in f.items:
            if o['kind']!='text':continue
            fn='arialbd.ttf' if o['bold'] else 'arial.ttf'
            font=ImageFont.truetype('C:/Windows/Fonts/'+fn,o['size'])
            actual=max(font.getlength(l) for l in o['s'].split('\n'))
            if actual>o['w']:
                # Wrap prose by words, preserving logical lines; no silent text shrinking.
                lines=[]
                for line in o['s'].split('\n'):
                    acc=''
                    for word in line.split(' '):
                        trial=(acc+' '+word).strip()
                        if font.getlength(trial)>o['w'] and acc:lines.append(acc);acc=word
                        else:acc=trial
                    lines.append(acc)
                o['s']='\n'.join(lines)
            if len(o['s'].split('\n'))*o['size']*1.24>o['h']+4:
                warnings.append({'id':o['id'],'text':o['s'],'box':[o['x'],o['y'],o['w'],o['h']],'need':round(len(o['s'].split('\n'))*o['size']*1.24)})
        mx.append(f.export());qa.append({'n':n,'objects':len(f.items),'warnings':warnings})
    ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-ten-overviews.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'text-qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(qa,ensure_ascii=True,indent=2))

if __name__=='__main__':fit_and_export()
