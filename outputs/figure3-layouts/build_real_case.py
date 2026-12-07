from pathlib import Path
import sys, json, base64, re, hashlib, shutil, html
import xml.etree.ElementTree as ET
from urllib.parse import quote
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import Fig

ROOT=Path(__file__).resolve().parent
WORK=ROOT.parent.parent
AUDIT=WORK/'projects/kam-yz-engineering-rerun-20261029/semantic-audit/yz-semantic-audit-20261030-103405'
if (ROOT/'case-source').exists():AUDIT=ROOT/'case-source'
FRAMES=AUDIT/'case-evidence/244'
ATTEMPT=AUDIT/'attempts/webarena_verified/244/kam-yz-login-repair-20261030--current_directory'
INK='#193745'; BLUE='#38667F'; TEAL='#287E78'; RED='#B56157'; GOLD='#A57C34'
PB='#E1EFF5'; PG='#E4F1EB'; PR='#F7E4DF'; PY='#F8EBCD'; MUTED='#627681'; BORDER='#A7BBC5'

class Case(Fig):
    def __init__(self):
        super().__init__(); self.shots=[]
    def txt(self,x,y,w,h,s,size=28,bold=False,color=INK,align='left',serif=False):
        return self.text(x,y,w,h,s,size,color,bold,align,serif)
    def heading2(self,x,y,w,num,title):
        self.ellipse(x,y+6,42,42,BLUE,'none')
        self.txt(x,y+6,42,42,num,25,True,'white','center')
        self.txt(x+56,y,w-56,54,title,34,True,serif=True)
    def shot(self,frame,x,y,w,h,crop=(0,0,1280,900),border=True):
        if border:self.rect(x-2,y-2,w+4,h+4,'white',BORDER,3,1.7)
        sid=self.rect(x,y,w,h,'white','none',0)
        self.shots.append(dict(id=sid,frame=frame,x=x,y=y,w=w,h=h,crop=crop))
    def highlight(self,box,x,y,w,h,color=TEAL):
        cx,cy,cw,ch=box
        self.rect(x+cx*w/1280,y+cy*h/900,cw*w/1280,ch*h/900,'none',color,0,3)
    def arrow(self,a,b,color=TEAL,dash=False):self.line([a,b],color,4,True,dash)
    def graph(self,x,y,candidate=False):
        self.line([(x+20,y+47),(x+75,y+12),(x+132,y+47)],BLUE,3,False)
        self.line([(x+20,y+47),(x+75,y+85),(x+132,y+47)],BLUE,3,False)
        if candidate:self.line([(x+75,y+25),(x+75,y+70)],GOLD,3,True)
        for xx,yy,lab,fill in [(20,47,'C',PB),(75,12,'P',PY),(75,85,'M',PR),(132,47,'S',PG)]:
            self.ellipse(x+xx-18,y+yy-18,36,36,fill,BLUE,2)
            self.txt(x+xx-18,y+yy-18,36,36,lab,22,True,align='center')
    def traceicon(self,x,y):
        for i in (2,1,0):self.rect(x+i*9,y-i*8,105,95,'white',BLUE,5,1.6)
        for j,(lab,col) in enumerate([('O',PB),('A',PY),('F',PG)]):
            self.rect(x+12,y+12+j*25,24,20,col,'none',3)
            self.txt(x+12,y+12+j*25,24,20,lab,15,True,align='center')
            self.line([(x+45,y+22+j*25),(x+89,y+22+j*25)],BORDER,2,False)
    def evolution(self,x,y,w,h):
        self.rect(x,y,w,h,'white',BORDER,12,1.5,True)
        self.txt(x+20,y+8,w-40,44,'Between tasks · Workflow evolution (schematic)',31,True,TEAL,serif=True)
        unit=(w-60)/4
        for j in range(1,4):self.arrow((x+20+unit*j-34,y+135),(x+20+unit*j+2,y+135))
        self.traceicon(x+unit*.5-40,y+85)
        self.txt(x+20,y+195,unit-45,35,'Completed training traces',23,True,align='center')
        self.graph(x+unit+38,y+85);self.arrow((x+unit+193,y+132),(x+unit+235,y+132))
        self.graph(x+unit+260,y+85,True)
        self.txt(x+unit+20,y+195,unit-45,35,'Propose a graph edit  G → G′',23,True,align='center')
        cx=x+2*unit+30
        self.rect(cx,y+86,unit-75,40,PB,BLUE,5,1.5)
        self.txt(cx,y+86,unit-75,40,'Same frozen decision input',23,True,align='center')
        self.txt(cx,y+138,unit-75,40,'G → action     G′ → action',24,True,BLUE,'center')
        self.txt(cx,y+195,unit-75,35,'Local check · zero GUI rollout',23,True,align='center')
        cx=x+3*unit+38
        self.rect(cx,y+96,unit-90,68,PG,TEAL,9,2)
        self.txt(cx,y+96,unit-90,68,'Adopt / retain',28,True,TEAL,'center')
        self.txt(cx,y+195,unit-90,35,'Apply at the next task',23,True,align='center')
        self.line([(x+w-43,y+164),(x+w-16,y+164),(x+w-16,y+256),(x+16,y+256),(x+16,y+135),(x+unit*.5-60,y+135)],TEAL,2.2,True,True)
        self.txt(x+20,y+h-38,w-40,28,'Graph fixed within each task · Base LLM weights fixed · Task-local memory resets',21,color=MUTED,align='center')
    def save_case(self,slug,label,w,h):
        d=self.save(slug,label,w,h)
        svg=(d/'Figure3.svg').read_text(encoding='utf8')
        tree=ET.parse(d/'Figure3.drawio')
        for s in self.shots:
            data=base64.b64encode((FRAMES/(s['frame']+'.png')).read_bytes()).decode()
            crop=' '.join(map(str,s['crop']))
            a,b,c,e=s['crop']
            body=f'<defs><clipPath id="clip{s["id"]}"><rect x="{a}" y="{b}" width="{c}" height="{e}"/></clipPath></defs><image width="1280" height="900" clip-path="url(#clip{s["id"]})" href="data:image/png;base64,{data}"/>'
            inner=f'<svg xmlns="http://www.w3.org/2000/svg" width="{s["w"]}" height="{s["h"]}" viewBox="{crop}" preserveAspectRatio="xMidYMid meet">{body}</svg>'
            visible=f'<svg id="{s["id"]}" x="{s["x"]}" y="{s["y"]}" width="{s["w"]}" height="{s["h"]}" viewBox="{crop}" preserveAspectRatio="xMidYMid meet" overflow="hidden">{body}</svg>'
            svg=re.sub(r'<rect\b[^>]*\bid="'+s['id']+r'"[^>]*/>',lambda m:visible,svg)
            cell=tree.find('.//mxCell[@id="'+s['id']+'"]')
            cell.set('style','shape=image;imageAspect=0;aspect=fixed;verticalLabelPosition=bottom;image=data:image/svg+xml,'+quote(inner,safe='')+';')
        (d/'Figure3.svg').write_text(svg,encoding='utf8');tree.write(d/'Figure3.drawio',encoding='utf8',xml_declaration=True)
        original=d/'original-frames';original.mkdir(exist_ok=True)
        manifest=json.loads((AUDIT/'case-evidence/frames-manifest.json').read_text(encoding='utf8'))
        evidence=[]
        for frame in sorted(set(s['frame'] for s in self.shots)):
            source=FRAMES/(frame+'.png');sha=hashlib.sha256(source.read_bytes()).hexdigest()
            assert any(v['frame']==frame and v['sha256']==sha for v in manifest),frame
            shutil.copy2(source,original/source.name)
            evidence.append(dict(frame=frame,sha256=sha,source=str(source)))
        shutil.copy2(ATTEMPT/'official-eval.json',d/'official-eval.json')
        (d/'evidence.json').write_text(json.dumps(dict(task=244,snapshot='2026-10-30 archived run',screenshots=evidence,viewports=self.shots,official_score=1.0,mechanism_scope='Between-task evolution is a method schematic, not an observed update from this case.'),ensure_ascii=False,indent=2),encoding='utf8')
        return d

def timeline():
    f=Case();W=2400;H=1600
    f.txt(45,18,2310,62,'Semantic exploration through a real task',43,True,serif=True)
    f.txt(45,84,2310,32,'WebArena Verified #244 · Archived trajectory',24,color=MUTED)
    f.rect(45,132,2310,66,PB,'none',7)
    f.txt(66,139,2268,52,'Goal: Get the email address of the customer who is the most unhappy with Olivia zip jacket.',31,True)
    xs=[45,835,1625]
    titles=['Ambiguous identity','Revise the information route','Ground the answer in evidence']
    frames=['F13','F17','F18']
    for i,x in enumerate(xs):
        f.heading2(x,220,730,str(i+1),titles[i]);f.shot(frames[i],x,290,730,513.28125)
        f.txt(x+10,810,710,29,frames[i]+' · '+['Customers','All Reviews','Review #351'][i],22,color=MUTED)
    f.highlight((170,517,343,131),45,290,730,513.28125,RED)
    f.highlight((504,573,321,145),835,290,730,513.28125,BLUE)
    f.highlight((250,397,455,176),1625,290,730,513.28125,TEAL)
    crops=[(170,517,343,131),(504,573,321,145),(250,397,455,176)]
    for i,x in enumerate(xs):
        f.line([(x+365,848),(x+365,870)],BORDER,2,False,True)
        f.shot(frames[i],x,878,730,215,crops[i])
    f.txt(45,1100,730,65,'Two Emma records; author unresolved.\nRepeated clicks add no identity evidence.',27,color=RED)
    f.txt(835,1100,730,65,'Marketing → All Reviews → Edit #351\nE16–E18 · observed GUI actions',27,color=BLUE)
    f.txt(1625,1100,730,65,'Emma Lopez · emma.lopez@gmail.com\nProduct + author + one-star review',27,color=TEAL)
    f.arrow((782,545),(822,545));f.arrow((1572,545),(1612,545))
    f.rect(1980,223,375,47,PG,'none',8);f.txt(1980,223,375,47,'Official score: 1',27,True,TEAL,'center')
    # Keep the outcome badge away from the third column title.
    for o in f.items:
        if o['kind']=='text' and o.get('s')==titles[2]:o['w']=674;o['size']=30
    # Result badge belongs below the evidence rather than over the heading.
    for o in f.items[-2:]:o['y']=1180
    f.txt(45,1180,1875,40,'Within-task evidence: the monitor detects a loop; the planner redirects exploration to a more informative page.',25,color=MUTED)
    f.evolution(45,1250,2310,325)
    return f.save_case('18-case-timeline','真实案例 · 横向证据链',W,H)

def panels():
    f=Case();W=2200;H=1680
    f.txt(45,15,2110,62,'From an ambiguous name to a verified answer',42,True,serif=True)
    f.rect(45,91,2110,66,PB,'none',7)
    f.txt(66,98,2068,52,'Task #244: Find the email of the customer most unhappy with Olivia zip jacket.',31,True)
    f.line([(1100,185),(1100,1620)],BORDER,2,False,True)
    f.line([(45,885),(2155,885)],BORDER,2,False,True)
    f.heading2(45,185,1015,'1','Observe the ambiguity')
    f.shot('F13',45,253,650,457.03125)
    f.highlight((170,517,343,131),45,253,650,457.03125,RED)
    f.rect(735,282,320,185,PR,'none',10)
    f.txt(755,298,280,45,'Author = Emma?',27,True,RED)
    f.txt(755,349,280,95,'Emma Davis\nEmma Lopez',30,True)
    f.txt(735,505,320,138,'Name-cell clicks\nopen inline editing.\nIdentity stays unknown.',26,color=MUTED)
    f.shot('F13',45,737,490,115,(170,561,343,43))
    f.shot('F13',565,737,490,115,(170,604,343,43))
    f.heading2(1145,185,1010,'2','Detect the loop; change route')
    f.rect(1145,253,1010,97,PR,'none',9)
    f.txt(1165,260,970,80,'Monitor: no new identity evidence\nPlanner: inspect the review detail',28,True)
    f.shot('F17',1145,380,650,457.03125)
    f.highlight((1173,573,62,145),1145,380,650,457.03125,TEAL)
    for j,(lab,small) in enumerate([('Marketing','E16 · click (50, 470)'),('All Reviews','E17 · click (421, 548)'),('Edit #351','E18 · click (1194, 645)')]):
        yy=405+j*146
        f.rect(1835,yy,320,66,PG,TEAL,9,2);f.txt(1845,yy,300,66,lab,29,True,TEAL,'center')
        f.txt(1835,yy+68,320,38,small,21,color=MUTED,align='center')
        if j<2:f.arrow((1995,yy+111),(1995,yy+140))
    f.heading2(45,915,1010,'3','Verify the author and the answer')
    f.shot('F18',45,985,650,457.03125)
    f.highlight((250,397,455,176),45,985,650,457.03125,TEAL)
    f.rect(735,1010,320,290,PG,'none',10)
    f.txt(755,1025,280,45,'Evidence joined',28,True,TEAL)
    f.txt(755,1090,280,170,'Matching product\nReview author\nOne-star rating',27,True)
    f.rect(735,1330,320,92,PG,TEAL,10,2)
    f.txt(745,1330,300,92,'Official score: 1',29,True,TEAL,'center')
    f.shot('F18',45,1465,1010,128,(320,466,350,43))
    f.heading2(1145,915,1010,'4','Evolve between tasks')
    f.txt(1145,976,1010,38,'Method schematic · separate from the archived case',24,color=MUTED)
    # Compact clockwise loop, with a real same-input paired check.
    f.traceicon(1220,1070)
    f.txt(1150,1190,270,65,'Completed\ntraining traces',25,True,align='center')
    f.arrow((1380,1120),(1450,1120))
    f.graph(1485,1080);f.arrow((1650,1127),(1700,1127));f.graph(1740,1080,True)
    f.txt(1460,1190,460,55,'Propose  G → G′',27,True,align='center')
    f.arrow((1925,1127),(2055,1127));f.arrow((2055,1127),(2055,1300))
    f.rect(1540,1315,615,180,PB,BLUE,9,2)
    f.txt(1555,1325,585,45,'Same frozen decision input',28,True,align='center')
    f.txt(1555,1380,585,45,'G → action     G′ → action',29,True,BLUE,'center')
    f.txt(1555,1438,585,40,'Local check · zero GUI rollout',24,color=MUTED,align='center')
    f.arrow((1520,1405),(1430,1405))
    f.rect(1145,1345,280,120,PG,TEAL,9,2)
    f.txt(1160,1355,250,100,'Adopt / retain\nNext task',28,True,TEAL,'center')
    f.arrow((1285,1325),(1285,1260),TEAL,True)
    f.txt(1145,1540,1010,65,'Graph fixed within a task · LLM weights fixed\nTask-local memory resets at each new task',24,color=MUTED,align='center')
    f.txt(45,1630,2110,30,'Archived run: 2026-10-30 · Screenshots retain original pixels; insets are viewport crops.',22,color=MUTED,align='center')
    return f.save_case('19-case-panels','真实案例 · 四分格机制叙事',W,H)

if __name__=='__main__':
    print(timeline());print(panels())
