from engine import *

TITLES=['层级语义汇聚与工作流进化','任务交互与训练进化双层结构','中心角色图与条件证据回路']
NAVY='#304B70'; BLUE='#4778C5'; GREEN='#B8D69E'; LIGHT='#EDF4E5'; PEACH='#FAE6D8'; YELLOW='#FFF2CB'; GREY='#F1F1EF'; INK='#141414'

class Diagram(Fig):
    def __init__(self,n):
        self.num=n;self.title=TITLES[n-1];self.ref='user-reference';self.items=[];self.notes=[]
        self.t(30,3,2140,49,'SAGE: Semantic Exploration with Evolving Agent Workflows',35)
    def t(self,x,y,w,h,s,size=30,bold=False,color=INK,align='center'):
        return self.text(x,y,w,h,s,size,color,bold,align,False)
    def a(self,pts,dash=False,color=INK,width=2.8):
        self.line(pts,color,width,dash)
    def group(self,x,y,w,h,title,fill=LIGHT):
        self.rect(x,y,w,h,fill,NAVY,17,True,2.4)
        self.t(x+12,y+3,w-24,48,title,36,True)
    def card(self,x,y,w,h,title,body='',fill=GREY,size=29):
        self.rect(x,y,w,h,fill,NAVY,10,sw=2.5)
        if body:
            self.t(x+12,y+5,w-24,43,title,32,True)
            self.t(x+16,y+52,w-32,h-60,body,size)
        else:self.t(x+10,y+6,w-20,h-12,title,32,True)
    def node(self,x,y,label,fill=LIGHT,d=52):
        self.ellipse(x-d/2,y-d/2,d,d,fill,NAVY,2.5)
        self.t(x-d/2,y-d/2,d,d,label,30,True)
    def graph(self,x,y,w,h,variant=False):
        pos=[(x,y+h/2),(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h)]
        for a,b in [(0,1),(1,2),(0,3),(3,2)]+([(1,3)] if variant else []):
            ax,ay=pos[a];bx,by=pos[b];d=math.hypot(bx-ax,by-ay)
            self.a([(ax+26*(bx-ax)/d,ay+26*(by-ay)/d),(bx-26*(bx-ax)/d,by-26*(by-ay)/d)],color=BLUE if a==1 and b==3 else '#788A71',width=2.7)
        for (xx,yy),lab,col in zip(pos,['C','P','S','M'],['#E2EBF4',YELLOW,LIGHT,PEACH]):self.node(xx,yy,lab,col)
    def monitor(self,x,y,s=70):
        self.rect(x,y,s,s*.65,'#FAFCFD',NAVY,5,sw=2.4)
        self.rect(x+8,y+9,s*.22,s*.42,'#BDD4E8','none',0)
        for i in range(3):self.line([(x+s*.4,y+12+i*9),(x+s*.88,y+12+i*9)],'#8B9FB1',2,arrow=False)
        self.line([(x+s*.5,y+s*.65),(x+s*.5,y+s*.81)],NAVY,2,arrow=False)
        self.line([(x+s*.25,y+s*.81),(x+s*.75,y+s*.81)],NAVY,2.5,arrow=False)
    def tier(self,x,y,w,h,title,body,tint):
        self.rect(x,y,w,h,tint,'none',13)
        self.card(x+10,y+10,w-20,h-20,title,body,size=29)
    def pair(self,x,y,w,h):
        self.card(x,y,w,h,'Paired real-context check','')
        # Cover title-only center label and place the explicit compact structure.
        self.items.pop()
        self.t(x+10,y+5,w-20,42,'Paired real-context check',31,True)
        self.t(x+12,y+48,w-24,37,'Same screenshot + decision prefix',27)
        bw=(w-58)/2; yy=y+110;bh=h-160
        for bx,title,fill in [(x+18,'Parent Gₖ',LIGHT),(x+40+bw,'Candidate G′ₖ',PEACH)]:
            self.rect(bx,yy,bw,bh,fill,NAVY,9,sw=2.4)
            self.t(bx+6,yy+3,bw-12,36,title,29,True)
            self.t(bx+6,yy+41,bw-12,36,'→ first action',26)
        mid=x+w/2
        self.a([(mid,y+86),(mid,y+96),(x+18+bw/2,y+96),(x+18+bw/2,yy)],color=BLUE)
        self.a([(mid,y+96),(x+40+bw*1.5,y+96),(x+40+bw*1.5,yy)],color=BLUE)
        self.t(x+8,y+h-43,w-16,36,'Executability only · zero GUI execution',26)
    def footer(self):
        self.t(35,1157,2130,38,'Fixed base LLM weights  •  Graph fixed within each task  •  Task-local memory reset  •  Final graph frozen for testing',25,color=NAVY)

def figure1():
    f=Diagram(1)
    f.group(65,130,365,760,'Interaction',GREY)
    # Layered trace sheet.
    f.rect(97,207,305,648,'#E5E7E8','#A6AFBB',19)
    f.rect(86,195,305,648,'#FAFAF8','#A6AFBB',19)
    f.card(102,210,272,94,'Task i','Goal + constraints',size=28)
    for y,title,body in [(340,'Observation oₜ','Visible GUI'),(478,'Action aₜ','Solver → environment'),(616,'Observation oₜ₊₁','Screenshot + receipt')]:
        f.card(102,y,272,104,title,body,size=26)
    for a,b in [(304,340),(444,478),(582,616)]:f.a([(238,a),(238,b)])
    f.t(110,734,260,42,'•   •   •',36,True)
    f.t(110,781,260,42,'Executed evidence',27)
    f.group(545,130,895,760,'Task-local Semantic Exploration',LIGHT)
    f.tier(565,205,855,170,'Route hypothesis rₜ','Premise · mechanism · scope · planned steps\nExpected progress · reconsider condition','#C7DEB4')
    f.tier(565,452,855,170,'Semantic state zₜ','Visible facts vₜ · observed changes Δₜ\nUnknown conditions · source-linked segments Σₜ','#B8D69E')
    f.tier(565,699,855,170,'Grounded interaction evidence','Current screenshot · executed action · observed outcome\nEvidence IDs link reasoning to actual steps','#A9CE8C')
    for a,b,s in [(699,622,'Converter: evidence → semantic state'),(452,375,'Planner: state → candidate route')]:
        f.a([(615,a),(615,b)]);f.a([(1370,a),(1370,b)])
        f.t(650,b+8,685,a-b-16,s,29)
    f.a([(430,784),(545,784)])
    f.t(432,693,109,78,'trace\ninput',27)
    f.group(1550,130,590,760,'Workflow Evolution',PEACH)
    f.card(1572,198,546,96,'Completed training traces','Observations · actions · feedback',size=28)
    f.card(1572,329,546,126,'Propose candidate G′ₖ','Roles · edges · conditional gates\nStructure and protocol checks',size=28)
    f.pair(1572,490,546,242)
    f.card(1572,767,546,101,'Adopt / retain workflow','Bind at the next task boundary',size=28)
    for a,b in [(294,329),(455,490),(732,767)]:f.a([(1845,a),(1845,b)],color=BLUE)
    f.a([(1440,784),(1490,784),(1490,246),(1572,246)],dash=True,color=NAVY)
    f.group(65,950,2075,188,'Evidence-guided Feedback & Conditional Experience',YELLOW)
    xs=[90,615,1140,1665];ws=[475,475,475,450]
    cards=[('Monitor / Critic','Progress · completion · missing evidence'),('Task-local memory Mₜ','condition · lesson · avoid_when · source_steps'),('Applicability check','Adopt · recheck · revise · retry'),('Route revision','Keep valid completed subgoals')]
    for i,((title,body),x,w) in enumerate(zip(cards,xs,ws)):
        f.card(x,1006,w,120,title,body,size=26)
        if i<3:f.a([(x+w,1062),(xs[i+1],1062)],color=BLUE)
    f.a([(238,890),(238,950)])
    f.a([(1890,950),(1890,924),(1467,924),(1467,291),(1440,291)],dash=True,color=BLUE)
    f.t(460,895,870,44,'Feedback refines the route within the current task',29)
    # Training-time update wraps around the entire figure.
    f.a([(2140,814),(2173,814),(2173,81),(30,81),(30,257),(102,257)],dash=True,color=BLUE,width=3.4)
    f.t(520,87,1210,38,'Workflow update across training tasks; Gₖ remains fixed within task i',28,color=NAVY)
    f.footer();return f

def figure2():
    f=Diagram(2)
    f.group(65,140,2075,386,'Task-time Interaction: a Fixed Workflow, an Evolving Route',LIGHT)
    xx=[90,620,1150,1680];ww=[465,465,465,435]
    contents=[('Task & observation','Goal · constraints · GUI screenshot\nRecent executed interactions'),('Semantic conversion','Facts vₜ · changes Δₜ\nUnknowns · evidence-linked segments'),('Route planning','Premise · steps · progress signal\nReconsider when evidence changes'),('GUI execution','Solver → action aₜ\nEnvironment → observation oₜ₊₁')]
    for i,(x,w,(title,body)) in enumerate(zip(xx,ww,contents)):
        f.rect(x,211,w,214,['#D9E5EE','#C8DFB8','#B4D197','#E9EBD6'][i],'none',12)
        f.card(x+9,220,w-18,196,title,body,size=29)
        if i<3:f.a([(x+w,321),(xx[i+1],321)])
    f.t(100,450,2020,45,'Conditional role graph Gₖ governs Converter, Planner, Solver, Monitor, Critic and recovery branches',30)
    f.group(65,571,2075,235,'Within-task Evidence & Experience',YELLOW)
    xs=[90,620,1150,1680]
    data=[('Monitor / Critic','Progress · stalled · uncertain\nVerify goal / request GUI evidence'),('Conditional experience','condition · lesson · avoid_when\nsource_steps: executed evidence'),('Applicability','App · page · object · state\nAdopt / recheck / revise / retry'),('Updated route rₜ₊₁','Revise unsupported premises\nPreserve valid completed subgoals')]
    for i,(x,w,(title,body)) in enumerate(zip(xs,ww,data)):
        f.card(x,636,w,147,title,body,size=28)
        if i<3:f.a([(x+w,709),(xs[i+1],709)],color=BLUE)
    f.a([(1900,526),(1900,549),(325,549),(325,571)],color=BLUE)
    f.a([(2140,708),(2165,708),(2165,110),(1382,110),(1382,140)],dash=True,color=BLUE)
    f.t(780,73,1020,39,'Local evidence guides semantic exploration',29,color=NAVY)
    f.group(65,851,2075,287,'Training-time Workflow Evolution',PEACH)
    f.card(90,919,375,192,'Completed trajectories','Real observations\nActions and feedback',size=29)
    f.card(515,919,410,192,'Candidate workflow G′ₖ','Modify roles · edges · gates\nStructure / protocol checks',size=29)
    f.card(975,919,650,192,'Paired parent / candidate check','Identical screenshot + decision prefix\nRun to first action request; zero GUI execution\nCheck executability',size=28)
    f.card(1675,919,440,192,'Next-task adoption','Adopt or retain Gₖ\nFreeze final graph for testing',size=29)
    for a,b in [(465,515),(925,975),(1625,1675)]:f.a([(a,1015),(b,1015)],color=BLUE)
    f.a([(80,526),(40,526),(40,1015),(90,1015)],dash=True,color=NAVY)
    f.a([(2115,1015),(2185,1015),(2185,62),(20,62),(20,183),(65,183)],dash=True,color=BLUE,width=3)
    f.footer();return f

def figure3():
    f=Diagram(3)
    f.group(65,142,555,348,'Task & Semantic State',LIGHT)
    f.card(87,208,511,111,'Task i + current GUI','Goal · constraints · visible observation',size=28)
    f.card(87,352,511,130,'Converter','Facts · changes · unknowns\nSource-linked semantic segments',size=28)
    f.a([(343,319),(343,352)])
    f.group(65,548,555,342,'Route Hypotheses',LIGHT)
    f.card(87,614,511,127,'Planner','Premise · mechanism · scope · steps\nExpected progress + reconsider condition',size=27)
    f.card(87,774,511,94,'Evidence-guided revision','Retain valid completed subgoals',size=28)
    f.a([(343,741),(343,774)])
    f.group(690,142,820,748,'Conditional Role Workflow Gₖ','#EDF2E7')
    f.t(716,205,768,46,'Shared task state · frozen base LLM weights',29)
    # Conditional role graph, visibly central rather than a linear role list.
    pos={'C':(820,345),'P':(1380,345),'S':(1380,650),'M':(820,650),'K':(1100,500)}
    for a,b in [('C','P'),('P','S'),('S','M'),('M','C')]:
        ax,ay=pos[a];bx,by=pos[b];d=math.hypot(bx-ax,by-ay)
        f.a([(ax+37*(bx-ax)/d,ay+37*(by-ay)/d),(bx-37*(bx-ax)/d,by-37*(by-ay)/d)],color=NAVY)
    # Completion checks and evidence-seeking path.
    f.a([(1343,650),(1240,650),(1240,500),(1137,500)],color=BLUE)
    f.a([(1063,500),(958,500),(958,345),(857,345)],dash=True,color=BLUE)
    for lab,(x,y) in pos.items():f.node(x,y,lab,{'C':'#DDE9F5','P':YELLOW,'S':'#C7DDB1','M':PEACH,'K':'#E5E0EE'}[lab],74)
    for x,y,s in [(735,261,'Converter'),(1295,261,'Planner'),(1295,699,'Solver'),(735,699,'Monitor'),(1000,548,'Critic')]:f.t(x,y,170 if s!='Critic' else 200,42,s,30,True)
    f.t(1000,407,340,42,'Gates + recovery',28)
    f.card(716,777,768,88,'GUI action → environment → observation','',fill='#E3EAF1')
    f.group(1580,142,560,348,'Execution & Verification',PEACH)
    f.card(1602,208,516,111,'Solver executes aₜ','Observe the real environment response',size=28)
    f.card(1602,352,516,130,'Monitor / Critic','Progress · completion · missing evidence\nInspect GUI or enter recovery',size=28)
    f.a([(1860,319),(1860,352)])
    f.group(1580,548,560,342,'Task-local Experience',YELLOW)
    f.card(1602,614,516,127,'Conditional memory Mₜ','condition · lesson · avoid_when\nsource_steps: executed evidence',size=29)
    f.card(1602,774,516,94,'Applicability check','Adopt · recheck · revise · retry',size=29)
    f.a([(1860,741),(1860,774)])
    f.a([(620,345),(690,345)])
    f.a([(620,677),(657,677),(657,515),(690,515)])
    f.a([(1510,345),(1580,345)])
    f.a([(1860,490),(1860,548)],color=BLUE)
    f.a([(1580,820),(1545,820),(1545,918),(343,918),(343,890)],color=BLUE,dash=True)
    f.group(65,960,2075,178,'Workflow Evolution across Training Tasks',PEACH)
    cards=[(88,410,'Completed trajectories','Propose roles / links / gates'),(548,870,'Paired parent / candidate verification','Same context → first action request · zero GUI execution'),(1468,648,'Adopt / retain at next task boundary','Freeze the final workflow for testing')]
    for i,(x,w,title,body) in enumerate(cards):
        f.card(x,1018,w,98,title,body,size=27)
        if i<2:f.a([(x+w,1067),(cards[i+1][0],1067)],color=BLUE)
    f.a([(2116,1067),(2174,1067),(2174,84),(1100,84),(1100,142)],dash=True,color=BLUE,width=3.1)
    f.t(1180,91,950,39,'Update the role graph only between training tasks',29,color=NAVY)
    f.footer();return f

def build():
    mx=ET.Element('mxfile',host='app.diagrams.net',type='device');report=[]
    for fn in [figure1,figure2,figure3]:
        f=fn();warnings=[]
        for o in f.items:
            if o['kind']!='text':continue
            font=ImageFont.truetype('C:/Windows/Fonts/'+('timesbd.ttf' if o['bold'] else 'times.ttf'),o['size'])
            lines=[]
            for line in o['s'].split('\n'):
                acc=''
                for word in line.split(' '):
                    trial=(acc+' '+word).strip()
                    if acc and font.getlength(trial)>o['w']:lines.append(acc);acc=word
                    else:acc=trial
                lines.append(acc)
            o['s']='\n'.join(lines)
            if len(lines)*o['size']*1.24>o['h']+5:warnings.append({'text':o['s'],'box':[o['x'],o['y'],o['w'],o['h']],'needed':round(len(lines)*o['size']*1.24)})
        mx.append(f.export());report.append({'figure':f.num,'objects':len(f.items),'warnings':warnings})
    ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-three-hierarchies.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'text-qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(report,ensure_ascii=True,indent=2))
if __name__=='__main__':build()
