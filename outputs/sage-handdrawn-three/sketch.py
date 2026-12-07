from redraw import Paper
from engine import *
from PIL import ImageFont

TITLES=['角色库—语义探索—交互执行','交互与进化双回路','中心工作流与证据环路']
class Sketch(Paper):
    def __init__(self,n):
        self.num=n;self.title=TITLES[n-1];self.ref=18;self.items=[];self.notes=[]
        self.ink='#242722';self.soft='#58614C';self.b='#536E80';self.g='#597949';self.o='#B07A26';self.p='#647C50'
        self.pb='#DCE7F1';self.pg='#E4EACE';self.po='#F9E7CB';self.pp='#F6F0D8'
        self.text(25,4,2150,49,'SAGE  ·  Semantic exploration with evolving agent workflows',31,self.ink,False,'center',True)
    def tx(self,x,y,w,h,s,sz=25,c=None,bold=False,hand=False,align='center'):
        return self.text(x,y,w,h,s,sz,c or self.ink,bold,align,hand)
    def frame(self,x,y,w,h,title,tint='#ECEDE3',head='#B6C395'):
        self.rect(x,y,w,h,tint,'#9AAF7E',0,sw=2)
        self.rect(x,y,w,58,head,'#9AAF7E',0,sw=2)
        self.tx(x+10,y+3,w-20,50,title,32,hand=True)
    def inset(self,x,y,w,h,title,fill='#F5F0DF',labelw=None):
        self.rect(x,y+15,w,h-15,fill,self.ink,28,sw=2.4)
        lw=labelw or min(w-28,max(180,len(title)*16))
        self.rect(x+(w-lw)/2,y,lw,44,'#F8F7EE',self.ink,0,sw=2)
        self.tx(x+(w-lw)/2+6,y+2,lw-12,38,title,27,hand=True)
    def arrow(self,p,c=None,dash=False,sw=3):self.line(p,c or self.g,sw,dash)
    def broad(self,a,b,c=None):
        # Two strokes form an outlined, editable broad connector.
        self.line([a,b],self.ink,15,arrow=True)
        self.line([a,b],c or '#88A568',10,arrow=True)
        # A visible arrowhead remains distinct at review scale.
        dx=b[0]-a[0];dy=b[1]-a[1];ll=math.hypot(dx,dy);ux=dx/ll;uy=dy/ll
        self.line([(b[0]-ux*18-uy*12,b[1]-uy*18+ux*12),b,(b[0]-ux*18+uy*12,b[1]-uy*18-ux*12)],c or '#6F8B55',5,arrow=False)
    def token(self,x,y,s,label,c,diamond=False):
        if diamond:self.diamond(x,y,s,s,c,self.b)
        else:self.ellipse(x,y,s,s,c,self.b,2)
        self.tx(x,y,s,s,label,23,bold=True)
    def rolebank(self,x,y,w,h):
        self.frame(x,y,w,h,'Role & State Library')
        self.inset(x+18,y+80,w-36,340,'Conditional roles',self.pg)
        roles=[('C','Converter','Visual → semantic',self.pb),('P','Planner','Hypotheses / routes','#F7DEB2'),('S','Solver','Grounded GUI action','#DDEACB'),('M','Monitor','Progress / evidence','#F5D6CD'),('K','Critic','Completion / checks','#E9DDEB')]
        for i,(a,b,c,d) in enumerate(roles):
            yy=y+140+i*53;self.token(x+38,yy,33,a,d,i==4)
            self.tx(x+85,yy-2,w-115,31,b,25,c=self.b,bold=True,align='left')
            self.tx(x+85,yy+26,w-115,27,c,21,align='left')
        self.inset(x+18,y+452,w-36,250,'Shared task state',self.pb)
        self.tx(x+37,y+505,w-74,177,'Goal + screenshot\nSemantic state zₜ\nRoute rₜ + local memory Mₜ\nAction / feedback records',25,align='left')
        self.inset(x+18,y+733,w-36,h-755,'Frozen base LLM','#F5EAD8')
        self.icon('robot',x+38,y+802,65,self.b)
        self.tx(x+120,y+794,w-145,80,'Shared weights\nRole-specific prompts',24)
        self.tx(x+30,y+910,w-60,70,'Gₖ = (Vₖ, Eₖ, Γₖ)\nRoles · edges · gates',26,hand=False)
        self.tx(x+30,y+h-88,w-60,60,'Graph fixed within each task\nFinal graph frozen for testing',22,c=self.g)
    def semantic_panel(self,x,y,w,h):
        self.frame(x,y,w,h,'Semantic Route Exploration')
        # Task and observation callouts feed a vertical converter and branching routes.
        a=w*.31;cx=x+a+40;cw=115;rx=cx+cw+50;rw=x+w-20-rx
        self.inset(x+18,y+80,a,145,'Task query','#F8E2D8')
        self.tx(x+32,y+126,a-28,82,'User goal\n+ visible constraints',25,hand=True)
        self.inset(x+18,y+247,a,175,'Observation',self.pb)
        self.screen_icon(x+45,y+302,100)
        self.tx(x+158,y+301,a-153,100,'Current GUI\n+ recent actions',24)
        self.rect(cx,y+105,cw,307,'#F5F5EE',self.ink,9,sw=2)
        self.tx(cx+5,y+116,cw-10,285,'C\nO\nN\nV\nE\nR\nT',27,hand=True)
        self.arrow([(x+18+a,y+159),(cx,y+159)],'#B56E5E')
        self.arrow([(x+18+a,y+334),(cx,y+334)],self.b)
        self.inset(rx,y+80,rw,145,'Semantic state',self.pg)
        self.tx(rx+15,y+130,rw-30,74,'Facts vₜ · changes Δₜ\nUnknowns · source-linked segments Σₜ',24)
        self.arrow([(cx+cw,y+160),(rx,y+160)])
        self.inset(rx,y+260,rw,h-285,'Route hypotheses','#FBF0D7')
        self.token(rx+20,y+330,27,'',self.pg)
        self.arrow([(rx+47,y+343),(rx+85,y+316),(rx+110,y+316)],'#C1735B')
        self.arrow([(rx+47,y+343),(rx+85,y+383),(rx+110,y+383)],self.g)
        self.tx(rx+119,y+293,rw-132,49,'A: refuted premise → revise',24,c='#A65342',hand=True,align='left')
        self.tx(rx+119,y+360,rw-132,49,'B: supported route → act',24,c=self.g,hand=True,align='left')
        self.tx(rx+20,y+426,rw-40,70,'Mechanism · scope · planned steps\nProgress signal + reconsider condition',24)
        self.arrow([(rx+rw/2,y+225),(rx+rw/2,y+260)])
        self.tx(x+22,y+448,a+cw+40,h-465,'Evidence guides route revision;\nvalid completed subgoals are retained.',23,c=self.g,hand=True)
    def routecard(self,x,y,w,h):
        self.inset(x,y,w,h,'Evidence-guided routes','#F8EBCF')
        self.tx(x+18,y+52,w-36,42,'Planner: hypothesis + mechanism + scope',24,bold=True)
        self.token(x+22,y+126,25,'',self.pg)
        self.arrow([(x+47,y+139),(x+90,y+116),(x+112,y+116)],'#BA695A')
        self.arrow([(x+47,y+139),(x+90,y+183),(x+112,y+183)],self.g)
        self.tx(x+120,y+92,w-140,50,'Refuted premise → revise',25,c='#A65342',hand=True,align='left')
        self.tx(x+120,y+159,w-140,50,'Supported route → GUI action',25,c=self.g,hand=True,align='left')
        if h<300:self.tx(x+20,y+213,w-40,35,'Progress signal · reconsider conditions',24)
        else:self.tx(x+20,y+229,w-40,h-245,'Planned steps · expected progress\nReconsider when evidence changes',25)
    def execution(self,x,y,w,h):
        self.frame(x,y,w,h,'Grounded GUI Execution')
        self.inset(x+18,y+82,w-36,170,'Active workflow',self.pg)
        cols=[self.pb,'#F4D6B7','#D8E9C5','#F4D5D1','#E1D8EF'];labs=['C','P','S','M','K']
        gap=(w-100)/5
        for i in range(5):
            xx=x+40+i*gap;self.token(xx,y+146,40,labs[i],cols[i],i==4)
            if i<4:self.arrow([(xx+43,y+166),(xx+gap-6,y+166)],self.b)
        self.tx(x+30,y+204,w-60,35,'Conditional gates · evidence / recovery branches',23)
        self.inset(x+18,y+285,w-36,h-307,'Execute & observe',self.pb)
        self.icon('robot',x+40,y+355,65,self.b);self.icon('cursor',x+w*.43,y+355,60,self.o);self.screen_icon(x+w-135,y+355,100)
        self.arrow([(x+113,y+385),(x+w*.43-10,y+385)])
        self.arrow([(x+w*.43+63,y+385),(x+w-147,y+385)])
        self.tx(x+25,y+437,w-50,42,'Solver → GUI action → environment',26,hand=True)
        self.arrow([(x+w-80,y+449),(x+w-80,y+h-27),(x+52,y+h-27),(x+52,y+425)],self.g)
        self.tx(x+85,y+h-75,w-160,38,'New screenshot + action receipt',23,c=self.g)
        self.arrow([(x+w/2,y+252),(x+w/2,y+285)])
    def evidence(self,x,y,w,h,framed=True):
        if framed:self.frame(x,y,w,h,'Monitor & Local Experience',head='#DCD29A')
        yy=y+78 if framed else y+12
        self.inset(x+18,yy,w-36,175,'Progress & completion','#F6F4E7')
        self.icon('monitor',x+36,yy+67,58,self.o)
        self.tx(x+110,yy+52,w-137,107,'Progress · stalled · uncertain\nCritic: verify goal with evidence\nMissing evidence → inspect / recover',24)
        my=yy+200;self.inset(x+18,my,w-36,h-(my-y)-23,'Task-local memory','#EEF0DB')
        self.icon('records',x+38,my+65,62,self.g)
        self.tx(x+115,my+54,w-143,85,'condition · lesson\navoid_when · source_steps',25,align='left')
        self.tx(x+35,y+h-87,w-70,60,'Executed-step evidence only\nReset at each new task',24,c=self.g)
    def evolution2(self,x,y,w,h,compact=False):
        self.frame(x,y,w,h,'Workflow Evolution from Traces',head='#E3D491')
        if compact:
            xx=x+20;cw=w*.25;vw=w*.43;rw=w-cw-vw-85;yy=y+82;hh=h-105
            self.inset(xx,yy,cw,hh,'Propose G′ₖ',self.po)
            gw=min(320,cw-50);self.smallgraph(xx+(cw-gw)/2,yy+57,gw,80,True)
            self.tx(xx+10,yy+hh-37,cw-20,30,'Roles · gates · flow',24)
            vx=xx+cw+25;self.pairsketch(vx,yy,vw,hh)
            ex=vx+vw+25;self.inset(ex,yy,rw,hh,'Adopt / retain',self.pg)
            self.tx(ex+15,yy+54,rw-30,hh-65,'Bind at next task\nFreeze final graph\nfor testing',24)
            self.arrow([(xx+cw,yy+hh/2),(vx,yy+hh/2)])
            self.arrow([(vx+vw,yy+hh/2),(ex,yy+hh/2)])
            return
        tx=x+18;tw=w*.28;gx=tx+tw+22;gw=w-tw-58;yy=y+83
        self.inset(tx,yy,tw,h-105,'Training traces',self.po)
        for i in range(3):
            self.rect(tx+25+i*5,yy+62+i*54,tw-60,44,['#DDE5EE','#E8EBD4','#F1DBCE'][i],self.b,0)
            self.tx(tx+28+i*5,yy+62+i*54,tw-66,44,['Observation','Action','Feedback'][i],24)
        self.tx(tx+15,yy+245,tw-30,h-370,'Completed tasks\n↓ propose / check\nAdopt / retain\nat next task',24,hand=True)
        self.inset(gx,yy,gw,190,'Parent → candidate',self.pg)
        self.smallgraph(gx+30,yy+60,gw*.34,100)
        self.smallgraph(gx+gw*.61,yy+60,gw*.34,100,True)
        self.arrow([(gx+gw*.4,yy+110),(gx+gw*.57,yy+110)],self.b)
        self.tx(gx+10,yy+160,gw-20,30,'Change structure; keep base LLM fixed',23)
        self.pairsketch(gx,yy+215,gw,h-323)
        self.arrow([(tx+tw,yy+110),(gx,yy+110)],self.g)
    def pairsketch(self,x,y,w,h):
        self.inset(x,y,w,h,'Paired local verification','#F2EBDD')
        self.tx(x+15,y+46,w-30,32,'Same screenshot + decision prefix',24)
        yy=y+95;bw=(w-64)/2;bh=max(38,h-143)
        self.rect(x+20,yy,bw,bh,self.pg,self.b,7)
        self.rect(x+44+bw,yy,bw,bh,self.po,self.b,7)
        self.tx(x+25,yy+3,bw-10,bh-6,'Parent Gₖ → action' if bh<70 else 'Parent Gₖ\n→ first action',24)
        self.tx(x+49+bw,yy+3,bw-10,bh-6,'Candidate G′ₖ → action' if bh<70 else 'Candidate G′ₖ\n→ first action',24)
        self.arrow([(x+w/2,y+78),(x+w/2,y+86),(x+20+bw/2,y+86),(x+20+bw/2,yy)],self.b)
        self.arrow([(x+w/2,y+86),(x+44+bw*1.5,y+86),(x+44+bw*1.5,yy)],self.b)
        self.tx(x+14,y+h-38,w-28,32,'Executability check · zero GUI rollout',23)
    def footer(self):
        self.tx(30,1158,2140,34,'C: Converter   P: Planner   S: Solver   M: Monitor   K: Critic   •   Conditional role graph; fixed LLM weights; task-local experience.',22)

def make(n):
    f=Sketch(n)
    if n==1:
        f.rolebank(15,65,390,1070)
        f.semantic_panel(435,65,1080,550)
        f.evolution2(435,640,1080,495)
        f.execution(1545,65,640,550)
        f.evidence(1545,640,640,495)
        f.broad((405,310),(435,310));f.broad((1515,310),(1545,310))
        f.broad((1865,615),(1865,640))
        f.arrow([(1545,895),(1528,895),(1528,560),(1515,560)],f.g)
        f.arrow([(435,1050),(421,1050),(421,355),(405,355)],f.g,True)
    elif n==2:
        # Top execution loop; lower graph-evolution loop; middle carries actual route/evidence semantics.
        f.frame(15,65,2170,330,'Task-time Interaction under a Fixed Workflow')
        f.inset(35,145,430,225,'Task & observation',f.pb)
        f.screen_icon(58,218,110);f.tx(195,205,245,95,'Goal + constraints\nCurrent GUI screenshot',26)
        f.inset(510,145,725,225,'Conditional role graph',f.pg)
        for i,(a,c) in enumerate(zip(['C','P','S','M','K'],[f.pb,f.po,f.pg,'#F1D2CA','#E6D8EB'])):
            xx=550+i*132;f.token(xx,218,47,a,c,i==4)
            if i<4:f.arrow([(xx+50,241),(xx+117,241)])
        f.tx(535,295,675,48,'Roles · shared task state · gates · recovery branches',25)
        f.inset(1280,145,430,225,'GUI execution',f.po)
        f.icon('cursor',1315,215,75,f.o);f.screen_icon(1515,215,120)
        f.arrow([(1400,248),(1500,248)])
        f.tx(1300,315,390,35,'Action → visible environment',24)
        f.inset(1755,145,405,225,'Fresh evidence',f.pb)
        f.glass(1782,218,85);f.tx(1890,212,245,105,'Screenshot\n+ action receipt',26)
        for a,b in [(465,510),(1235,1280),(1710,1755)]:f.broad((a,255),(b,255))
        f.frame(15,425,1110,365,'Semantic Exploration',head='#C2CDA9')
        f.inset(35,505,370,260,'Converter',f.pb)
        f.tx(55,562,330,175,'App / object / visible facts\nObserved changes Δₜ\nUnknown conditions\nSource-linked segments Σₜ',26)
        f.routecard(440,505,660,260)
        f.arrow([(405,638),(440,638)])
        f.frame(1155,425,1030,365,'Progress Checks & Task-local Experience',head='#DCD29A')
        f.inset(1175,505,445,260,'Monitor / Critic','#F5F0DC')
        f.tx(1195,560,405,175,'Progress · stalled · uncertain\nVerify completion with evidence\nMissing evidence → GUI check\nExecution issue → recovery',25)
        f.inset(1650,505,510,260,'Conditional memory',f.pg)
        f.tx(1670,555,470,180,'condition · lesson · avoid_when\nsource_steps: executed evidence\nRecheck applicability\nReset at each new task',25)
        f.arrow([(1620,640),(1650,640)])
        f.evolution2(15,820,2170,315,True)
        f.arrow([(2000,395),(2000,410),(1400,410),(1400,425)],f.g)
        f.arrow([(1155,700),(1140,700),(1140,805),(780,805),(780,790)],f.g)
        f.arrow([(2000,1135),(2195,1135),(2195,405),(870,405),(870,395)],f.g,True)
        f.arrow([(1155,755),(1140,755),(1140,807),(380,807),(380,820)],f.p,True)
    else:
        # Four mechanism corners around the central conditional graph, with bottom update rail.
        f.frame(15,65,520,365,'Task & Semantic State')
        f.screen_icon(45,151,130)
        f.tx(200,147,310,104,'Goal + constraints\nCurrent GUI screenshot',26,hand=True)
        f.inset(35,270,480,135,'Converter',f.pb)
        f.tx(50,315,450,75,'Visible facts · changes · unknowns\nSource-linked semantic segments',25)
        f.routecard(15,465,520,340)
        f.frame(565,65,1050,740,'Conditional Workflow Gₖ',head='#B6C395')
        # Graph vertices and branches are large native objects.
        roles=[(750,230,'C','Converter',f.pb),(1390,230,'P','Planner',f.po),(1390,525,'S','Solver',f.pg),(750,525,'M','Monitor','#F1D3CB')]
        for xx,yy,a,b,c in roles:
            f.token(xx-35,yy-35,70,a,c)
            f.tx(xx-125,yy+50,250,45,b,29,hand=True)
        f.arrow([(790,230),(1350,230)],f.b)
        f.arrow([(1390,330),(1390,485)],f.g)
        f.arrow([(1350,525),(790,525)],f.g)
        f.arrow([(750,485),(750,330)],f.g)
        f.inset(915,350,345,180,'Critic / recovery','#F4EBD5')
        f.tx(930,405,315,104,'Missing evidence?\nInspect GUI → recheck',25,hand=True)
        f.arrow([(1350,525),(1280,525),(1280,445),(1260,445)],f.o)
        f.arrow([(1087,350),(1087,310),(1300,310)],f.o,True)
        f.inset(590,650,1000,130,'Graph-controlled interaction',f.pb)
        f.tx(610,702,960,60,'Agent → GUI action → environment → observation → agent',28)
        f.tx(840,170,445,40,'Shared state + conditional gates',24,c=f.g)
        f.frame(1645,65,540,365,'GUI Execution & Feedback')
        f.icon('cursor',1685,165,80,f.o);f.screen_icon(1965,165,150)
        f.broad((1780,202),(1945,202))
        f.inset(1665,300,500,105,'Observed transition',f.pb)
        f.tx(1680,343,470,45,'Before screenshot → action → after',24)
        f.frame(1645,465,540,340,'Task-local Evidence',head='#DCD29A')
        f.tx(1665,537,500,80,'Monitor: progress / stalled / uncertain\nCritic: completion / extra GUI check',25)
        f.inset(1665,640,500,140,'Conditional experience',f.pg)
        f.tx(1680,685,470,78,'condition · lesson · avoid_when · source_steps\nExecuted evidence; reset per task',23)
        f.evolution2(15,840,2170,295,True)
        f.broad((535,230),(565,230));f.broad((1615,230),(1645,230))
        f.broad((1900,430),(1900,465))
        f.arrow([(1645,630),(1630,630),(1630,820),(310,820),(310,805)],f.g)
        f.arrow([(2190,1080),(2195,1080),(2195,825),(1100,825),(1100,805)],f.p,True)
        f.arrow([(1550,805),(1550,825),(300,825),(300,840)],f.p,True)
        f.arrow([(535,615),(550,615),(550,445),(565,445)])
    f.footer();return f

def build():
    mx=ET.Element('mxfile',host='app.diagrams.net',type='device');report=[]
    for n in range(1,4):
        f=make(n);warn=[]
        for o in f.items:
            if o['kind']!='text':continue
            font=ImageFont.truetype('C:/Windows/Fonts/'+('comicbd.ttf' if o['bold'] else 'comic.ttf') if o['serif'] else 'C:/Windows/Fonts/'+('timesbd.ttf' if o['bold'] else 'times.ttf'),o['size'])
            lines=[]
            for line in o['s'].split('\n'):
                acc=''
                for word in line.split(' '):
                    trial=(acc+' '+word).strip()
                    if acc and font.getlength(trial)>o['w']:lines.append(acc);acc=word
                    else:acc=trial
                lines.append(acc)
            o['s']='\n'.join(lines)
            if len(lines)*o['size']*1.24>o['h']+5:warn.append({'text':o['s'],'box':[o['x'],o['y'],o['w'],o['h']],'needed':round(len(lines)*o['size']*1.24)})
        mx.append(f.export());report.append({'figure':n,'objects':len(f.items),'warnings':warn})
    ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-three-sketches.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'text-qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=True,indent=2))
if __name__=='__main__':build()
