from design import *
from zipfile import ZipFile
import hashlib, shutil

NAMES=['三分区全景','双时间尺度泳道','中心角色星图','嵌套适应闭环','折返交互故事板','分层系统剖面','环形探索与侧翼进化','训练到冻结测试','证据汇聚与工作流展开','双轮协同总览']
REFS=[1,3,4,8,21,10,13,17,28,11]

def base(n):
    f=D(n)
    f.items=[]
    f.txt(40,20,250,'SAGE',36,True,f.ink,45,'left')
    f.txt(280,25,1260,'Semantic exploration guided by experience',27,False,f.soft,40,'left')
    return f

def node(f,x,y,w,title,sub,icon='graph',color=None):
    c=color or f.b
    f.card(x,y,w,116,'white',c,14)
    f.icon(icon,x+14,y+18,48,c)
    f.txt(x+76,y+14,w-90,title,25,True,c,38,'left')
    f.txt(x+18,y+65,w-36,sub,22,False,f.ink,36,'center')

def label(f,x,y,w,s,c=None): f.txt(x,y,w,s,23,True,c or f.soft,38)

def two_new():
    f=base(2)
    f.region(35,110,1530,325,'Within a task  /  fixed workflow',f.g,f.pg)
    f.region(35,535,1530,290,'Between training tasks  /  workflow update',f.p,f.pp)
    specs=[('Observe','Goal + screenshot','goal'),('Abstract','Converter: facts','convert'),('Explore','Planner + local evidence','plan'),('Act & inspect','Solver / Critic / Monitor','robot')]
    for i,(a,b,c) in enumerate(specs):
        x=65+i*375;node(f,x,205,325,a,b,c,f.g)
        if i<3:f.arr([(x+325,263),(x+365,263)],f.g)
    f.arr([(1350,321),(1350,400),(200,400),(200,321)],f.o)
    label(f,400,351,750,'GUI execution → new observation → revise route',f.o)
    f.traincompact(90,619,1400)
    f.arr([(1500,435),(1500,480),(50,480),(50,600),(260,600),(260,619)],f.p,True)
    label(f,600,439,360,'Completed trajectories',f.p)
    f.arr([(1315,745),(1315,790),(1550,790),(1550,96),(1145,96),(1145,205)],f.p,True)
    return f.tail()

def five_new():
    f=base(5)
    coords=[(65,125),(590,125),(1115,125),(1115,450),(590,450),(65,450)]
    ss=[('01 Observe','Goal + GUI screenshot','goal',f.b),('02 Abstract','Converter: facts + unknowns','convert',f.b),('03 Explore','Planner: route hypotheses','plan',f.g),('04 Act & check','Solver + Critic → GUI','robot',f.g),('05 Interpret','Monitor: progress / stalled','monitor',f.o),('06 Remember locally','Evidence → route revision','records',f.o)]
    for (x,y),(a,b,c,d) in zip(coords,ss):node(f,x,y,410,a,b,c,d)
    for p in [[(475,183),(580,183)],[(1000,183),(1105,183)],[(1320,241),(1320,440)],[(1115,508),(1010,508)],[(590,508),(485,508)]]:f.arr(p,f.g)
    f.arr([(270,450),(270,340),(1320,340),(1320,241)],f.o)
    label(f,520,295,600,'Task-local evidence guides the next route',f.o)
    f.arr([(270,450),(35,450),(35,183),(65,183)],f.b)
    f.region(65,650,1460,175,'Training-time workflow evolution',f.p,f.pp)
    f.trainrail(85,711,.95)
    f.arr([(1470,566),(1550,566),(1550,701),(1510,701)],f.p,True)
    f.arr([(1485,780),(1545,780),(1545,98),(795,98),(795,125)],f.p,True)
    return f.tail()

def six_new():
    f=base(6)
    # Distinct architectural cross-section: left interfaces, middle layers, right lifecycle.
    f.region(35,110,280,710,'Visual interface',f.b,f.pb)
    f.scene(54,190,.94)
    f.icon('cursor',136,565,75,f.b);label(f,50,665,245,'GUI action',f.b)
    layers=[('Semantic state','Converter · visible facts · observed changes · unknowns',f.b,f.pb),('Route and task-local experience','Planner · hypotheses · progress signals · evidence',f.g,f.pg),('Conditional role workflow','Solver · Critic · Monitor · recovery branches',f.o,f.po)]
    for i,(t,s,c,p) in enumerate(layers):
        y=125+i*225;f.region(365,y,825,165,t,c,p)
        f.txt(390,y+77,775,s,24,False,f.ink,50)
        if i<2:f.arr([(780,y+165),(780,y+215)],f.g)
    f.arr([(315,300),(340,300),(340,215),(365,215)],f.b)
    f.arr([(365,665),(280,665)],f.b)
    f.arr([(405,740),(405,785),(1160,785),(1160,515)],f.o)
    label(f,535,748,495,'New visual evidence revises routes',f.o)
    f.region(1240,110,325,710,'Workflow evolution',f.p,f.pp)
    f.training(1255,210,.94)
    f.arr([(1190,660),(1215,660),(1215,250),(1255,250)],f.p,True)
    f.arr([(1290,700),(1220,700),(1220,610),(1190,610)],f.p,True)
    return f.tail()

def seven_new():
    f=base(7)
    f.ellipse(65,120,1000,690,f.pg,'none')
    # Clockwise outer task cycle, central active graph, independent right update column.
    nodes=[(370,135,'Observe','Goal + screenshot','goal'),(730,335,'Abstract / plan','Converter + Planner','plan'),(370,660,'Act / inspect','Solver + Critic → GUI','robot'),(50,335,'Interpret evidence','Monitor + local records','monitor')]
    for x,y,a,b,c in nodes:node(f,x,y,300,a,b,c,f.g)
    f.arr([(670,193),(880,193),(880,335)],f.g)
    f.arr([(880,451),(880,718),(670,718)],f.g)
    f.arr([(370,718),(200,718),(200,451)],f.o)
    f.arr([(200,335),(200,193),(370,193)],f.o)
    f.icon('graph',470,349,110,f.b)
    label(f,360,478,330,'Active role graph',f.b)
    f.txt(365,520,325,'Conditional coordination\nRoute revision + recovery',23,False,f.soft,75)
    f.region(1145,115,420,700,'Training-time evolution',f.p,f.pp)
    f.training(1190,205,1.05)
    f.arr([(1030,393),(1100,393),(1100,249),(1190,249)],f.p,True)
    f.arr([(1215,720),(1090,720),(1090,620),(535,620),(535,598)],f.p,True)
    return f.tail()

def nine_new():
    f=base(9)
    # Hourglass: visual/semantic evidence converges on an active graph, then training fans out.
    for x,t,s,ic,c in [(50,'Visual observation','Goal + current screenshot','goal',f.b),(585,'Semantic routes','Converter + Planner','plan',f.g),(1120,'Task-local evidence','Monitor + interaction records','records',f.o)]:
        node(f,x,130,430,t,s,ic,c)
        dest={50:520,585:800,1120:1080}[x]
        f.arr([(x+215,246),(x+215,280),(dest,280),(dest,340)],c)
    f.region(440,340,720,190,'Active role workflow',f.g,f.pg)
    f.icon('robot',478,413,65,f.b);f.icon('critic',655,413,65,f.g)
    f.txt(755,417,370,'Solver + Critic → GUI action',25,True,f.b,60)
    f.arr([(550,447),(640,447)],f.g)
    f.arr([(440,435),(130,435),(130,246)],f.b)
    f.txt(280,330,155,'New\nscreenshot',22,True,f.b,70)
    f.arr([(1160,435),(1490,435),(1490,246)],f.o)
    f.txt(1260,330,180,'Progress +\nevidence',22,True,f.o,70)
    f.arr([(800,530),(800,635)],f.p,True)
    label(f,825,555,600,'Completed training trajectories',f.p)
    f.region(45,635,1510,190,'Candidate generation, local checking and publication',f.p,f.pp)
    for x,a,b,ic in [(75,'Propose graph','Roles / links / conditions','graph'),(590,'Paired local trial','Same recorded input · zero GUI','critic'),(1105,'Adopt or retain','Freeze final graph for testing','freeze')]:node(f,x,695,420,a,b,ic,f.p)
    f.arr([(495,753),(580,753)],f.p,True);f.arr([(1010,753),(1095,753)],f.p,True)
    f.arr([(1525,750),(1580,750),(1580,90),(800,90),(800,130)],f.p,True)
    return f.tail()

def ten_new():
    f=base(10)
    f.ellipse(55,160,700,620,f.pg,'none');f.ellipse(850,160,700,620,f.pp,'none')
    label(f,90,100,630,'Task-time semantic exploration',f.g)
    label(f,900,100,610,'Training-time graph evolution',f.p)
    # Two independent wheels coupled through trajectories / released graph.
    a=[(220,185,'Observe & abstract','Goal · GUI · Converter','convert'),(410,390,'Explore & execute','Planner · Solver · Critic','robot'),(80,610,'Monitor & remember','Progress · task-local evidence','monitor')]
    b=[(1035,185,'Read trajectories','Completed training tasks','records'),(1190,390,'Propose & check','Graph · paired local trial','graph'),(900,610,'Adopt or retain','Next task / frozen test graph','freeze')]
    for group,c in [(a,f.g),(b,f.p)]:
        for x,y,t,s,ic in group:node(f,x,y,330,t,s,ic,c)
    f.arr([(550,243),(575,243),(575,390)],f.g)
    f.arr([(575,506),(575,668),(410,668)],f.g)
    f.arr([(80,668),(60,668),(60,243),(220,243)],f.o)
    f.arr([(1200,301),(1200,340),(1355,340),(1355,390)],f.p,True)
    f.arr([(1355,506),(1355,668),(1230,668)],f.p,True)
    f.arr([(900,668),(870,668),(870,243),(1035,243)],f.p,True)
    f.arr([(740,448),(840,448),(840,243),(1035,243)],f.p,True)
    f.txt(752,465,105,'Training\ntraces',21,True,f.p,70)
    f.arr([(900,730),(900,805),(650,805),(650,506)],f.p,True)
    label(f,625,765,260,'Released graph',f.p)
    return f.tail()

builders=[one,two_new,three,four,five_new,six_new,seven_new,eight,nine_new,ten_new]
root=Path(__file__).resolve().parent
mx=ET.Element('mxfile',host='app.diagrams.net',type='device');qa=[]
for n,builder in enumerate(builders,1):
    f=builder();f.title=NAMES[n-1];f.ref=REFS[n-1]
    # Correct unsupported historical novelty claim in reused lifecycle layout.
    for ob in f.items:
        if ob['kind']=='text':
            ob['s']=ob['s'].replace('Unseen test tasks','Held-out test tasks').replace('Revise when evidence changes','Revise with new evidence').replace('GUI environment','GUI environment')
            ob['size']=max(16,ob['size'])
    warnings=[]
    for ob in f.items:
        if ob['kind']=='text':
            fn='georgiab.ttf' if ob['serif'] and ob['bold'] else 'arialbd.ttf' if ob['bold'] else 'arial.ttf'
            font=ImageFont.truetype('C:/Windows/Fonts/'+fn,ob['size'])
            width=max(font.getlength(t) for t in ob['s'].split('\n'))
            if width>ob['w']:
                ob['size']=int(ob['size']*ob['w']/width)
            if ob['size']<16:warnings.append(ob['s'])
    page=f.export();page.set('name',f'{n:02d} {NAMES[n-1]}');mx.append(page)
    qa.append({'figure':n,'reference':f.ref,'layout':f.title,'objects':len(f.items),'small_text_warnings':warnings})
ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-all-10.drawio',encoding='utf-8',xml_declaration=True)
(root/'qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(qa,ensure_ascii=False,indent=2))

