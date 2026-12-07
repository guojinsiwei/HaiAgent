from engine import *
from PIL import Image,ImageDraw
import copy

PALETTES=[
 ['#22507A','#149B8D','#F09845','#8A61BB','#EEF5FC','#EAF7F1','#FFF2E1','#F2ECFA'],
 ['#25376A','#008F9C','#F2A541','#D45F77','#EFF2FA','#E7F5F6','#FFF5DF','#FCEBF0'],
 ['#215A80','#508D4E','#E1943C','#8064B2','#ECF5FB','#EFF6E7','#FFF1DF','#F1ECF8'],
 ['#264B67','#128C9B','#EF7C54','#8962AD','#EBF4F7','#E7F6F4','#FFF0E7','#F4EDFA'],
 ['#385CAD','#229B82','#D9824E','#AA608D','#EFF3FD','#EAF8F0','#FFF1E7','#F9EDF5'],
 ['#274B63','#159E9A','#E8A243','#7666BB','#EDF4F8','#E9F8F4','#FFF6DF','#F0EEFB'],
 ['#37668C','#5C9664','#DE8556','#8C6CAF','#EFF6FA','#EDF6EA','#FFF1E8','#F4EDFA'],
 ['#315D90','#2F9A87','#EEA23F','#9A65AF','#EDF3FC','#E9F7F2','#FFF4E0','#F6EEFA'],
 ['#2A5268','#4A8868','#D77D42','#9869AB','#EEF5F6','#EFF5E9','#FFF1DF','#F7EEF8'],
 ['#305593','#119F9E','#EE8F5B','#9170C4','#EEF3FB','#E8F7F5','#FFF0E4','#F1EEFA']]
TITLES=['Illustrated triptych','Two feedback loops','Role-graph constellation','Nested adaptation','Semantic storyboard','Architecture bands','Orbital framework','Train-to-test lifecycle','Exploration ribbon','Connected visual atlas']
CN=['插画式三分区','双闭环长卷','角色星图','嵌套适应环','语义探索故事板','系统架构带','环形轨道','训练至测试生命周期','探索主线与反馈带','连通式视觉图谱']

class D(Fig):
    def __init__(self,n):
        self.num=n;self.ref=[1,3,4,8,10,11,13,17,21,28][n-1];self.title=TITLES[n-1];self.items=[];self.notes=[]
        self.b,self.g,self.o,self.p,self.pb,self.pg,self.po,self.pp=PALETTES[n-1]
        self.ink='#203044';self.soft='#66778A'
        self.text(40,15,200,43,'SAGE',36,self.ink,True,serif=True)
        self.text(210,24,1300,32,'Semantic exploration  +  adaptive workflows',24,self.soft)
    def txt(self,x,y,w,s,size=23,bold=False,c=None,h=34,align='center'):
        return self.text(x,y,w,h,s,size,c or self.ink,bold,align)
    def arr(self,pts,c=None,dash=False,sw=3):return self.line(pts,c or self.b,sw,dash)
    def stroke(self,pts,c=None,sw=3):return self.line(pts,c or self.ink,sw,arrow=False)
    def card(self,x,y,w,h,fill='white',c=None,r=20,shadow=False):
        if shadow:self.rect(x+5,y+6,w,h,'#E3E9EE','none',r)
        return self.rect(x,y,w,h,fill,c or '#CBD6E0',r,sw=1.7)
    def region(self,x,y,w,h,title,c,fill,number=None):
        self.rect(x,y,w,h,fill,'none',24)
        if number:
            self.ellipse(x+20,y+16,32,32,c,'none');self.txt(x+20,y+17,32,str(number),18,True,'white',30)
            xx=x+63
        else:xx=x+22
        self.txt(xx,y+15,w-(xx-x)-20,title,26,True,c,36,'left')
    def chip(self,x,y,w,s,c,fill):
        self.rect(x,y,w,33,fill,'none',9);self.txt(x+5,y+1,w-10,s,18,True,c,30)
    def check(self,x,y,s=24,c=None):self.stroke([(x,y+s*.5),(x+s*.36,y+s*.85),(x+s,y)],c or self.g,3.5)
    def cross(self,x,y,s=20,c=None):
        self.stroke([(x,y),(x+s,y+s)],c or self.o,3);self.stroke([(x+s,y),(x,y+s)],c or self.o,3)
    def icon(self,kind,x,y,s=64,c=None):
        c=c or self.b; k=s/64
        start=len(self.items)
        # Local 64 x 64 icon primitives: every stroke and shape is editable.
        if kind=='goal':
            self.rect(12,6,39,51,'white',c,5,sw=2.5)
            self.rect(22,1,20,11,c,'none',4)
            for yy in [23,35,47]:self.rect(20,yy,6,6,self.po,c,1);self.stroke([(32,yy+3),(44,yy+3)],c,2)
        elif kind=='convert':
            self.rect(4,7,27,26,self.pb,c,5,sw=2)
            self.ellipse(9,12,6,6,self.o,'none')
            self.stroke([(7,29),(16,21),(23,27),(28,18)],c,2)
            self.arr([(28,42),(39,42)],c,False,2.5)
            for yy,ww,col in [(6,21,self.g),(25,25,c),(44,19,self.o)]:self.rect(38,yy,ww,12,col,'none',4)
        elif kind=='plan':
            self.ellipse(7,7,50,50,self.po,c,2.5)
            self.diamond(21,12,23,41,'white',c)
            self.ellipse(28,28,9,9,c,'none')
            self.stroke([(32,0),(32,7)],c,2);self.stroke([(32,57),(32,64)],c,2)
        elif kind=='robot':
            self.rect(8,17,48,36,self.pb,c,10,sw=2.5)
            self.rect(1,28,7,17,self.po,c,3);self.rect(56,28,7,17,self.po,c,3)
            self.stroke([(32,17),(32,8)],c,2.5);self.ellipse(27,1,10,10,self.o,c,2)
            self.ellipse(19,29,7,7,c,'none');self.ellipse(39,29,7,7,c,'none')
            self.stroke([(24,44),(40,44)],c,2.5)
        elif kind=='critic':
            self.stroke([(32,3),(56,13),(54,36),(47,50),(32,62),(17,50),(10,36),(8,13),(32,3)],c,3)
            self.check(20,24,26,self.g)
        elif kind=='monitor':
            self.ellipse(3,18,58,30,self.po,c,2.5);self.ellipse(22,20,24,26,'white',c,2)
            self.ellipse(29,27,10,12,c,'none')
            self.stroke([(32,7),(32,1)],c,2);self.stroke([(12,13),(7,7)],c,2);self.stroke([(52,13),(57,7)],c,2)
        elif kind=='records':
            self.rect(17,5,38,46,self.po,c,5,sw=2)
            self.rect(9,13,38,46,'white',c,5,sw=2)
            for yy,ww in [(25,22),(34,18),(43,23)]:self.stroke([(17,yy),(17+ww,yy)],c,2)
            self.ellipse(39,41,22,22,self.pg,c,2);self.check(44,47,12,self.g)
        elif kind=='freeze':
            for ang in [0,60,120]:
                dx=math.cos(math.radians(ang))*25;dy=math.sin(math.radians(ang))*25
                self.stroke([(32-dx,32-dy),(32+dx,32+dy)],c,3)
                for sign in [-1,1]:
                    xx=32+dx*sign*.68;yy=32+dy*sign*.68
                    for aa in [ang+140,ang-140]:self.stroke([(xx,yy),(xx+sign*9*math.cos(math.radians(aa)),yy+sign*9*math.sin(math.radians(aa)))],c,2)
        elif kind=='cursor':
            self.stroke([(11,3),(11,48),(24,38),(35,59),(45,53),(34,33),(51,32),(11,3)],c,3)
        elif kind=='graph':
            pts=[(9,32),(31,9),(55,29),(31,56)]
            for a,b in [(0,1),(1,2),(2,3),(3,0),(1,3)]:self.stroke([pts[a],pts[b]],c,2.5)
            for xx,yy in pts:self.ellipse(xx-6,yy-6,12,12,'white',c,2.5)
        for ob in self.items[start:]:
            if ob['kind']=='line':ob['pts']=[(x+a*k,y+b*k) for a,b in ob['pts']];ob['sw']*=k
            else:
                for key,v in [('x',x),('y',y)]:ob[key]=v+ob[key]*k
                ob['w']*=k;ob['h']*=k
                if 'sw' in ob:ob['sw']*=k
    def browser(self,x,y,w=235,h=155):
        self.rect(x+7,y+7,w,h,'#DDE5EB','none',12)
        self.rect(x,y,w,h,'white',self.b,12,sw=2.2)
        self.rect(x,y,w,28,self.b,'none',10)
        for i in range(3):self.ellipse(x+12+i*14,y+10,6,6,['#F4B666','#E7F2F4','#8CD3BA'][i],'none')
        self.rect(x+14,y+43,w*.25,h-58,self.pb,'none',5)
        for k in range(3):self.rect(x+21,y+53+k*23,w*.18,8,['#C0CFDE',self.g,'#C0CFDE'][k],'none',3)
        self.rect(x+w*.35,y+44,w*.55,15,self.pb,'none',4)
        self.rect(x+w*.35,y+72,w*.31,9,'#DEE5E9','none',3)
        self.rect(x+w*.35,y+92,w*.46,9,'#DEE5E9','none',3)
        self.rect(x+w*.35,y+h-38,w*.35,24,self.pg,self.g,4,sw=2)
        self.icon('cursor',x+w*.68,y+h-48,35,self.o)
    def scene(self,x,y,s=1):
        def draw():
            self.icon('goal',10,0,44,self.b);self.txt(61,3,180,'Task goal',25,True,self.b,40,'left')
            self.browser(10,68,235,154)
            self.chip(40,244,180,'GUI environment',self.b,self.pb)
        self.place(draw,x,y,s)
    def semantics(self,x,y,s=1):
        def draw():
            self.icon('convert',5,0,56,self.b);self.txt(72,5,182,'Converter',25,True,self.b,42,'left')
            for i,(t,col,pale) in enumerate([('Visible state',self.b,self.pb),('Observed change',self.g,self.pg),('Unknowns',self.o,self.po)]):
                yy=80+i*48;self.card(13+i*6,yy,228,40,'white',col,8)
                self.ellipse(27+i*6,yy+13,13,13,col,'none');self.txt(54+i*6,yy+4,172,t,20,False,self.ink,32,'left')
            self.txt(10,238,250,'Task-relevant semantics',19,False,self.soft)
        self.place(draw,x,y,s)
    def routes(self,x,y,s=1):
        def draw():
            self.icon('plan',5,0,54,self.g);self.txt(74,5,177,'Planner',25,True,self.g,42,'left')
            self.ellipse(9,118,34,34,self.pg,self.g,2)
            self.arr([(43,135),(77,135),(77,91),(115,91)],self.g)
            self.arr([(77,135),(77,178),(115,178)],self.o,True)
            self.card(115,67,134,48,self.pg,self.g,10)
            self.txt(120,73,125,'Route A',23,True,self.g,34)
            self.card(115,154,134,48,self.po,self.o,10)
            self.txt(120,160,125,'Route B',23,True,self.o,34)
            self.check(267,80,22,self.g);self.cross(268,169,20,self.o)
            self.txt(5,226,290,'Hypothesis · progress signal',19,False,self.soft)
            self.txt(5,252,290,'Revise when evidence changes',18,False,self.soft)
        self.place(draw,x,y,s)
    def executor(self,x,y,s=1):
        def draw():
            self.icon('robot',16,6,75,self.b);self.icon('critic',174,9,72,self.g)
            self.arr([(100,47),(162,47)],self.g)
            self.txt(0,92,115,'Solver',25,True,self.b)
            self.txt(150,92,125,'Critic',25,True,self.g)
            self.card(35,155,204,73,self.pb,self.b,14)
            self.icon('cursor',52,164,48,self.o);self.txt(106,172,118,'Action aₜ',24,True,self.b)
            self.arr([(211,126),(211,144)],self.g)
            self.txt(5,247,270,'Ground · inspect · recover',19,False,self.soft)
        self.place(draw,x,y,s)
    def feedback(self,x,y,s=1):
        def draw():
            self.icon('monitor',4,5,59,self.o);self.txt(78,11,215,'Monitor',25,True,self.o,35,'left')
            self.icon('records',9,85,77,self.o)
            self.txt(105,86,222,'Task-local evidence',22,True,self.ink,35,'left')
            self.txt(105,125,215,'Conditions + records',19,False,self.soft,32,'left')
            self.chip(45,190,254,'Continue / recover / revise',self.o,self.po)
        self.place(draw,x,y,s)
    def mini_graph(self,x,y,w=130,h=75,c=None,variant=0):
        c=c or self.p
        points=[(x+6,y+h*.45),(x+w*.35,y+5),(x+w*.74,y+13),(x+w*.94,y+h*.77),(x+w*.40,y+h*.91)]
        edges=[(0,1),(1,2),(2,3),(3,4),(4,0)]
        if variant:edges.extend([(1,4),(4,2)])
        for a,b in edges:self.stroke([points[a],points[b]],c,2)
        for i,(xx,yy) in enumerate(points):self.ellipse(xx-7,yy-7,14,14,[self.pb,self.pg,self.pb,self.po,self.po][i],c,2)
    def training(self,x,y,s=1,compact=False):
        def draw():
            # Three graphical stages: records, graph candidates, paired validation.
            self.icon('records',0,6,65,self.p);self.txt(75,8,245,'Training trajectories',23,True,self.p,45,'left')
            for i in range(3):
                self.rect(27+i*72,88,63,54,'white',self.p,6,sw=2)
                self.rect(28+i*72,89,61,10,self.p,'none',4)
                self.stroke([(38+i*72,115),(65+i*72,115),(65+i*72,126)],self.g,2)
            self.arr([(142,147),(142,174)],self.p,True)
            self.txt(0,182,300,'Candidate workflows',23,True,self.p)
            self.card(12,228,126,103,'white',self.p,10)
            self.card(165,228,126,103,'white',self.p,10)
            self.mini_graph(24,244,97,61,self.p,0);self.mini_graph(177,244,97,61,self.p,1)
            self.arr([(138,280),(165,280)],self.p,True)
            self.arr([(150,336),(150,363)],self.p,True)
            self.icon('critic',18,381,58,self.p)
            self.txt(86,373,218,'Paired local trial',23,True,self.p,40,'left')
            self.txt(86,413,218,'Same input · zero GUI',19,False,self.soft,34,'left')
            self.chip(25,471,270,'Adopt / retain graph',self.p,self.pp)
        self.place(draw,x,y,s)
    def trainrail(self,x,y,s=1):
        def draw():
            self.icon('records',5,17,65,self.p);self.txt(80,17,216,'Trajectories',23,True,self.p,34,'left')
            self.txt(80,54,216,'Completed interactions',18,False,self.soft,28,'left')
            self.arr([(300,52),(355,52)],self.p,True)
            self.mini_graph(379,19,115,65,self.p,1)
            self.txt(511,16,230,'Graph candidates',23,True,self.p,35,'left');self.txt(511,54,230,'Roles · links · conditions',18,False,self.soft,28,'left')
            self.arr([(755,52),(810,52)],self.p,True)
            self.icon('critic',834,16,65,self.p)
            self.txt(912,15,242,'Paired local trial',23,True,self.p,35,'left');self.txt(912,54,242,'Same input · zero GUI',18,False,self.soft,28,'left')
            self.arr([(1164,52),(1214,52)],self.p,True)
            self.chip(1237,35,230,'Adopt / retain',self.p,self.pp)
        self.place(draw,x,y,s)
    def traincompact(self,x,y,w=940):
        step=w/4
        for i,(ic,label,sub) in enumerate([('records','Trajectories','Completed training tasks'),('graph','Candidates','Roles / links / conditions'),('critic','Local trial','Same input · zero GUI'),('graph','Adopt / retain','Next-task workflow')]):
            cx=x+(i+.5)*step
            self.icon(ic,cx-30,y,60,self.p)
            self.txt(cx-step/2+3,y+66,step-6,label,22,True,self.p,30)
            self.txt(cx-step/2+3,y+100,step-6,sub,17,False,self.soft,26)
            if i<3:self.arr([(cx+46,y+31),(cx+step-46,y+31)],self.p,True)
    def place(self,draw,x,y,s=1):
        start=len(self.items);draw()
        for ob in self.items[start:]:
            if ob['kind']=='line':ob['pts']=[(x+a*s,y+b*s) for a,b in ob['pts']];ob['sw']*=s
            else:
                ob['x']=x+ob['x']*s;ob['y']=y+ob['y']*s;ob['w']*=s;ob['h']*=s
                if 'sw' in ob:ob['sw']*=s
                if 'size' in ob:ob['size']=round(ob['size']*s)
    def tail(self):
        self.txt(40,853,1520,'Task-local evidence  •  Raw screenshots retained for grounding  •  Train-only graph updates  •  Fixed LLM weights',18,False,self.soft)
        return self

def one():
    f=D(1)
    f.region(35,92,335,727,'Observe & abstract',f.b,f.pb,1)
    f.region(393,92,777,727,'Explore, act and revise',f.g,f.pg,2)
    f.region(1193,92,372,727,'Evolve the graph',f.p,f.pp,3)
    f.scene(71,163,.94);f.semantics(72,493,.94)
    f.arr([(189,430),(189,491)],f.b)
    f.routes(429,173,1.03);f.executor(836,190,1.03)
    f.arr([(739,311),(824,311)],f.g)
    f.feedback(632,519,1.06)
    f.arr([(1082,397),(1145,397),(1145,555),(948,555)],f.o)
    f.arr([(669,585),(669,609)],f.o)
    f.arr([(659,643),(411,643),(411,312),(438,312)],f.o)
    f.arr([(326,621),(382,621),(382,305),(429,305)],f.b)
    f.arr([(871,397),(804,397),(804,158),(48,158),(48,344),(80,344)],f.b)
    f.txt(484,484,297,'GUI action + new observation',18,False,f.b)
    f.training(1222,192,1)
    f.arr([(1145,555),(1180,555),(1180,234),(1222,234)],f.p,True)
    f.arr([(1247,680),(1210,680),(1210,829),(535,829),(535,803)],f.p,True)
    f.chip(445,770,660,'Active workflow: roles, information flow and activation',f.g,'white')
    return f.tail()

def two():
    f=D(2)
    f.region(35,102,1530,403,'Task interaction loop',f.g,f.pg,1)
    f.scene(67,176,.95);f.semantics(388,176,.95);f.routes(725,176,.95);f.executor(1154,178,.95)
    for pts in [[(311,300),(373,300)],[(636,300),(707,300)],[(1018,300),(1139,300)]]:f.arr(pts,f.g)
    f.arr([(1187,360),(1135,360),(1135,484),(190,484),(190,437)],f.b)
    f.txt(358,447,637,'Action aₜ  →  GUI  →  new visual evidence',20,False,f.b)
    f.region(35,539,515,277,'Task-local feedback',f.o,f.po,2)
    f.feedback(90,589,.85)
    f.arr([(190,484),(565,484),(565,592),(117,592),(117,593)],f.o)
    f.arr([(550,681),(574,681),(574,524),(1085,524),(1085,305),(1005,305)],f.o)
    f.region(583,557,982,259,'Training-time workflow evolution',f.p,f.pp,3)
    f.traincompact(613,648,920)
    f.arr([(1450,446),(1538,446),(1538,623),(728,623),(728,648)],f.p,True)
    f.arr([(1451,680),(1578,680),(1578,154),(1455,154),(1455,208)],f.p,True)
    f.txt(638,782,864,'Final graph frozen for testing',18,False,f.p)
    return f.tail()

def three():
    f=D(3)
    f.region(35,110,330,567,'Visual interface',f.b,f.pb)
    f.scene(66,193,1)
    f.icon('convert',145,514,65,f.b);f.txt(71,585,255,'Converter → semantics',22,True,f.b)
    f.ellipse(440,120,716,550,f.pg,'#CAD9C5',2)
    f.txt(560,136,482,'Conditional role graph',29,True,f.g)
    poses=[(547,245,'convert','Converter',f.b),(809,222,'plan','Planner',f.g),(1010,382,'robot','Solver',f.b),(819,553,'critic','Critic',f.g),(549,494,'monitor','Monitor',f.o)]
    for a,b in [(0,1),(1,2),(2,3),(3,4),(4,1)]:
        p1=poses[a];p2=poses[b];f.arr([(p1[0],p1[1]),(p2[0],p2[1])],f.g)
    for x,y,ic,t,c in poses:
        f.ellipse(x-49,y-49,98,98,'white',c,2);f.icon(ic,x-30,y-31,60,c)
        f.txt(x-76,y+54,152,t,22,True,c)
    f.arr([(313,568),(401,568),(401,245),(498,245)],f.b)
    f.arr([(1059,382),(1177,382),(1177,650),(50,650),(50,353),(76,353)],f.b)
    f.region(1192,110,373,567,'Evidence-driven routes',f.o,f.po)
    f.routes(1230,190,.98);f.icon('records',1243,513,67,f.o)
    f.txt(1321,507,213,'Local evidence',22,True,f.o,39,'left');f.txt(1321,549,213,'Conditions + records',18,False,f.soft,32,'left')
    f.arr([(1156,382),(1210,382)],f.g);f.arr([(1243,546),(1148,546),(1148,594),(597,594),(597,532)],f.o)
    f.region(35,709,1530,115,'Training-time graph evolution',f.p,f.pp)
    # Compact rail is placed above the region label baseline instead of text paragraphs.
    for o in f.items[-2:]:
        if o['kind']=='text':o['size']=20;o['y']=717;o['h']=28
    f.trainrail(62,751,1)
    f.arr([(1503,550),(1580,550),(1580,696),(37,696),(37,757),(99,757),(99,768)],f.p,True)
    f.arr([(1515,801),(1577,801),(1577,90),(800,90),(800,120)],f.p,True)
    return f.tail()

def four():
    f=D(4)
    f.region(35,95,1530,730,'SAGE  /  nested interaction and adaptation',f.p,f.pp)
    f.trainrail(65,173,1)
    f.region(92,334,1415,418,'Semantic exploration under the active graph',f.g,'#F4FAF6')
    f.scene(124,419,.83);f.semantics(423,419,.83);f.routes(732,419,.83);f.executor(1164,419,.83)
    for pts in [[(330,535),(412,535)],[(640,535),(723,535)],[(990,535),(1153,535)]]:f.arr(pts,f.g)
    f.icon('monitor',1048,564,59,f.o);f.icon('records',1048,640,54,f.o)
    f.txt(999,617,155,'Monitor',19,True,f.o)
    f.arr([(1188,609),(1117,609)],f.o)
    f.arr([(1048,670),(1005,670),(1005,482),(971,482)],f.o)
    f.arr([(1210,672),(1210,726),(243,726),(243,683)],f.b)
    f.txt(448,696,635,'GUI execution  →  new screenshot  →  updated evidence',20,False,f.b)
    f.arr([(1507,535),(1544,535),(1544,793),(54,793),(54,225),(70,225)],f.p,True)
    f.arr([(1430,258),(1430,306),(1300,306),(1300,334)],f.p,True)
    return f.tail()

def five():
    f=D(5)
    # Storyboard: each stage gets a different contour and pictorial payload.
    f.region(35,116,315,445,'01  Observe',f.b,f.pb)
    f.scene(66,210,1)
    f.region(383,90,315,445,'02  Abstract',f.g,f.pg)
    f.semantics(410,183,1)
    f.region(731,116,354,445,'03  Explore',f.o,f.po)
    f.routes(756,210,1)
    f.region(1118,90,447,445,'04  Act & inspect',f.p,f.pp)
    f.executor(1200,183,1)
    f.arr([(350,330),(383,330)],f.b);f.arr([(698,330),(731,330)],f.g);f.arr([(1085,330),(1118,330)],f.o)
    f.arr([(1439,379),(1543,379),(1543,626),(190,626),(190,504)],f.b)
    f.icon('monitor',677,563,59,f.o);f.icon('records',764,563,59,f.o)
    f.txt(845,572,300,'Monitor + local evidence',21,True,f.o)
    f.arr([(735,590),(735,550),(911,550),(911,500)],f.o)
    f.txt(270,577,380,'Action → GUI → observation',20,False,f.b)
    f.region(35,664,1530,162,'Workflow evolution between training tasks',f.p,f.pp)
    f.trainrail(60,724,1)
    f.arr([(1439,379),(1581,379),(1581,648),(48,648),(48,712),(98,712),(98,741)],f.p,True)
    f.arr([(1535,776),(1590,776),(1590,77),(1350,77),(1350,90)],f.p,True)
    return f.tail()

def six():
    f=D(6)
    f.region(35,111,316,695,'Visual world',f.b,f.pb)
    f.scene(67,215,.98)
    f.icon('records',89,575,72,f.b);f.txt(169,576,155,'Visual\nfeedback',23,True,f.b,66)
    f.region(393,111,1172,300,'Semantic exploration',f.g,f.pg)
    f.semantics(435,177,.75);f.routes(801,177,.75);f.executor(1261,172,.75)
    f.arr([(351,293),(435,293)],f.b);f.arr([(639,289),(796,289)],f.g);f.arr([(1030,289),(1254,289)],f.g)
    f.region(393,446,1172,160,'Evidence closes the interaction loop',f.o,f.po)
    f.icon('monitor',440,511,67,f.o);f.txt(519,511,175,'Monitor',24,True,f.o,35,'left')
    f.icon('records',767,510,67,f.o);f.txt(845,512,260,'Task-local evidence',23,True,f.o,35,'left')
    f.chip(1199,525,303,'Continue / recover / revise',f.o,'white')
    f.arr([(694,547),(757,547)],f.o);f.arr([(1117,547),(1191,547)],f.o)
    f.arr([(1433,350),(1534,350),(1534,432),(121,432),(121,418)],f.b)
    f.arr([(125,647),(125,678),(372,678),(372,546),(435,546)],f.b)
    f.arr([(1345,525),(1345,425),(913,425),(913,389)],f.o)
    f.region(393,644,1172,162,'Workflow evolution',f.p,f.pp)
    f.traincompact(414,696,1115)
    f.arr([(1523,546),(1580,546),(1580,628),(403,628),(403,692),(553,692),(553,696)],f.p,True)
    f.arr([(1421,726),(1590,726),(1590,88),(1000,88),(1000,111)],f.p,True)
    return f.tail()

def seven():
    f=D(7)
    f.ellipse(404,124,788,554,f.pg,'#C9DCC9',2)
    f.ellipse(643,285,300,237,'white',f.g,2)
    f.icon('graph',746,314,94,f.g);f.txt(662,419,262,'Active role graph',25,True,f.g)
    f.txt(677,460,234,'Conditional coordination',18,False,f.soft)
    f.scene(55,161,.84);f.semantics(455,133,.78);f.routes(845,133,.78);f.executor(1262,161,.84)
    f.arr([(277,291),(434,291)],f.b);f.arr([(669,227),(835,227)],f.g);f.arr([(1091,291),(1241,291)],f.g)
    f.feedback(647,544,.84)
    f.arr([(1463,321),(1490,321),(1490,646),(930,646)],f.o)
    f.arr([(692,646),(359,646),(359,344),(302,344),(302,300)],f.b)
    f.arr([(814,544),(814,522)],f.o)
    f.arr([(943,403),(1189,403),(1189,284),(1244,284)],f.g)
    f.arr([(643,403),(588,403),(588,345)],f.g)
    f.region(35,744,1530,95,'',f.p,f.pp)
    f.trainrail(62,748,1)
    f.arr([(1479,401),(1579,401),(1579,731),(95,731),(95,765)],f.p,True)
    f.arr([(1522,800),(1590,800),(1590,98),(789,98),(789,285)],f.p,True)
    return f.tail()

def eight():
    f=D(8)
    f.region(35,101,1120,485,'Training-time interaction',f.g,f.pg,1)
    f.scene(66,209,.76);f.semantics(320,209,.76);f.routes(587,209,.76);f.executor(917,209,.76)
    for pts in [[(262,310),(310,310)],[(518,310),(580,310)],[(820,310),(910,310)]]:f.arr(pts,f.g)
    f.arr([(944,353),(890,353),(890,541),(169,541),(169,420)],f.b)
    f.icon('monitor',490,456,54,f.o);f.icon('records',567,456,54,f.o);f.txt(637,491,230,'Local evidence → routes',19,True,f.o)
    f.txt(475,510,84,'Monitor',18,True,f.o,25)
    f.arr([(702,456),(702,425)],f.o)
    f.region(35,620,1120,195,'Graph generation and verification',f.p,f.pp,2)
    f.traincompact(63,684,1060)
    f.arr([(1106,380),(1135,380),(1135,681),(145,681),(145,714),(165.5,714)],f.p,True)
    f.arr([(1022,715),(1172,715),(1172,86),(825,86),(825,101)],f.p,True)
    f.region(1200,101,365,714,'Freeze & test',f.b,f.pb,3)
    f.icon('freeze',1338,194,86,f.b);f.txt(1224,292,318,'Final workflow',25,True,f.b)
    f.card(1250,358,266,148,'white',f.b,18)
    f.mini_graph(1286,390,185,91,f.b,1)
    f.arr([(1383,506),(1383,553)],f.b)
    f.browser(1272,565,218,142)
    f.txt(1221,733,324,'Unseen test tasks',24,True,f.b)
    f.txt(1221,770,324,'Graph fixed · no learning',19,False,f.soft)
    f.arr([(1022,715),(1184,715),(1184,430),(1250,430)],f.p,True)
    return f.tail()

def nine():
    f=D(9)
    # White cards on a warm editorial sheet, with an unboxed exploration ribbon.
    f.rect(35,107,1530,709,'#FAF8F1','none',26)
    for x,w,title,c in [(64,267,'Visual world',f.b),(425,267,'Semantic state',f.g),(791,308,'Route exploration',f.o),(1212,299,'Grounded action',f.p)]:
        f.rect(x,134,w,7,c,'none',2);f.txt(x,153,w,title,25,True,c)
    f.scene(73,214,.9);f.semantics(436,214,.9);f.routes(807,214,.9);f.executor(1220,214,.9)
    for p in [[(315,338),(420,338)],[(679,338),(788,338)],[(1095,338),(1207,338)]]:f.arr(p,f.g)
    f.arr([(1435,385),(1525,385),(1525,531),(190,531),(190,461)],f.b)
    f.txt(417,492,626,'GUI action  →  observation  →  semantic feedback',21,False,f.b)
    f.card(65,584,421,200,'white',f.o,18,True)
    f.icon('monitor',84,609,72,f.o);f.icon('records',175,609,72,f.o)
    f.txt(259,612,200,'Monitor',25,True,f.o);f.txt(91,706,366,'Local evidence guides route revision',20,False,f.soft)
    f.arr([(486,659),(520,659),(520,552),(1130,552),(1130,338),(1095,338)],f.o)
    f.card(553,584,960,200,'white',f.p,18,True)
    f.txt(578,601,899,'Training-time workflow evolution',25,True,f.p,36,'left')
    f.traincompact(579,648,900)
    f.arr([(1445,431),(1543,431),(1543,570),(563,570),(563,644),(691,644),(691,648)],f.p,True)
    f.arr([(1400,678),(1578,678),(1578,86),(1050,86),(1050,134)],f.p,True)
    return f.tail()

def ten():
    f=D(10)
    f.region(35,108,355,697,'Visual interaction',f.b,f.pb,1)
    f.scene(86,215,.98)
    f.icon('records',91,594,80,f.b);f.txt(181,602,178,'Visual evidence',22,True,f.b,60)
    f.arr([(210,490),(210,570),(131,570),(131,594)],f.b)
    f.region(423,108,730,697,'Semantic exploration',f.g,f.pg,2)
    f.semantics(449,202,.91);f.routes(824,202,.91)
    f.arr([(685,327),(815,327)],f.g)
    f.arr([(1090,327),(1131,327),(1131,478),(546,478),(546,542)],f.g)
    f.arr([(390,638),(408,638),(408,324),(449,324)],f.b)
    f.card(458,542,655,209,'white',f.g,20)
    for x,ic,t,c in [(487,'robot','Solver',f.b),(706,'critic','Critic',f.g),(925,'monitor','Monitor',f.o)]:
        f.icon(ic,x+22,572,75,c);f.txt(x,666,130,t,24,True,c)
    f.arr([(631,612),(701,612)],f.g);f.arr([(850,612),(920,612)],f.o)
    f.arr([(985,542),(985,491),(987,491),(987,456)],f.o)
    f.arr([(729,751),(729,784),(57,784),(57,376),(96,376)],f.b)
    f.txt(661,711,436,'Task-local evidence informs the next route',18,False,f.o)
    f.region(1186,108,379,697,'Workflow evolution',f.p,f.pp,3)
    f.training(1218,209,1)
    f.arr([(1113,650),(1171,650),(1171,242),(1218,242)],f.p,True)
    f.arr([(1243,697),(1198,697),(1198,793),(1130,793),(1130,525),(788,525),(788,542)],f.p,True)
    f.chip(681,496,266,'Active role graph',f.g,'white')
    return f.tail()

BUILDERS=[one,two,three,four,five,six,seven,eight,nine,ten]
def build():
    mx=ET.Element('mxfile',host='app.diagrams.net',type='device');report=[]
    for f in [g() for g in BUILDERS]:
        warnings=[]
        for o in f.items:
            if o['kind']=='text':
                fn='georgiab.ttf' if o['serif'] and o['bold'] else 'arialbd.ttf' if o['bold'] else 'arial.ttf'
                font=ImageFont.truetype('C:/Windows/Fonts/'+fn,o['size'])
                for l in o['s'].split('\n'):
                    if font.getlength(l)>o['w']+1:warnings.append({'id':o['id'],'text':l,'w':o['w'],'actual':round(font.getlength(l),1)})
        mx.append(f.export());report.append({'n':f.num,'objects':len(f.items),'text_count':sum(o['kind']=='text' for o in f.items),'warnings':warnings})
    ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-10-Illustrated-Overviews.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'qa.json').write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps(report,indent=2))
if __name__=='__main__':build()
