from pathlib import Path
import json
from engine import Drawing, INK, MUTED, BLUE, GREEN, RED, PURPLE, PB, PG, PR, PP, LINE

ROOT=Path(__file__).resolve().parent
f=Drawing()
GOLD='#AA873D'; YELLOW='#FFF7DB'; DARK='#294756'

def text(x,y,w,h,s,size=28,color=INK,bold=False,align='left'):
    return f.text(x,y,w,h,s,size,color,bold,align)

def mail(x,y,w=62,h=44,color=GREEN,fill='white'):
    f.rect(x,y,w,h,fill,color,6,2.5)
    f.line([(x+3,y+4),(x+w/2,y+h*.58),(x+w-3,y+4)],color,2,False)
    f.line([(x+3,y+h-4),(x+w*.32,y+h*.49)],color,2,False)
    f.line([(x+w-3,y+h-4),(x+w*.68,y+h*.49)],color,2,False)

def person(x,y,s=1,color=BLUE):
    f.ellipse(x+15*s,y,30*s,30*s,PB,color,2)
    f.rect(x,y+37*s,60*s,39*s,PB,color,14*s,2)

def check(x,y,s=1,color=GREEN):
    f.line([(x,y+12*s),(x+12*s,y+25*s),(x+38*s,y)],color,4*s,False)

def cross(x,y,s=1,color=RED):
    f.line([(x,y),(x+23*s,y+23*s)],color,3*s,False)
    f.line([(x+23*s,y),(x,y+23*s)],color,3*s,False)

def click(x,y):
    f.ellipse(x-9,y-9,18,18,'white',GOLD,2)
    f.line([(x+35,y+46),(x+2,y+2)],DARK,5)
    for a,b in [((-17,-5),(-26,-10)),((-4,-18),(-7,-29)),((14,-14),(22,-23))]:
        f.line([(x+a[0],y+a[1]),(x+b[0],y+b[1])],GOLD,2,False)

def robot(x,y,s=1,color=BLUE,mood='normal'):
    # Same recognizable helper appears throughout the interaction story.
    f.line([(x+44*s,y),(x+44*s,y+15*s)],color,3,False)
    f.ellipse(x+38*s,y-10*s,12*s,12*s,YELLOW,color,2)
    f.rect(x,y+16*s,88*s,63*s,PB if color==BLUE else PP,color,17*s,2.5)
    for ex in [23,61]:f.ellipse(x+ex*s,y+35*s,9*s,12*s,color,'none')
    if mood=='sad':f.line([(x+31*s,y+67*s),(x+44*s,y+61*s),(x+57*s,y+67*s)],color,2.5,False)
    else:f.line([(x+30*s,y+60*s),(x+44*s,y+67*s),(x+58*s,y+60*s)],color,2.5,False)
    f.rect(x+15*s,y+85*s,58*s,43*s,'white',color,12*s,2.5)
    f.ellipse(x+36*s,y+97*s,16*s,16*s,PG,GREEN,1.5)
    f.line([(x+18*s,y+128*s),(x+10*s,y+141*s)],color,3,False)
    f.line([(x+70*s,y+128*s),(x+78*s,y+141*s)],color,3,False)

def thought(x,y,w,s,color=BLUE):
    f.rect(x,y,w,55,'white',color,17,2)
    text(x+10,y+7,w-20,41,s,25,color,True,'center')
    f.ellipse(x+19,y+61,10,10,'white',color,1.5)
    f.ellipse(x+10,y+76,6,6,'white',color,1.5)

def screen(x,y,w,h,title,color=BLUE):
    r=f.rect(x,y,w,h,'white',color,15,3)
    f.rect(x+2,y+2,w-4,44,PB if color==BLUE else PG,'none',13)
    text(x+16,y+6,w-56,34,title,26,color,True)
    for i in range(2):f.ellipse(x+w-32+i*13,y+20,6,6,color,'none')
    f.line([(x+1,y+46),(x+w-1,y+46)],color,1.5,False)
    f.line([(x+w/2,y+h),(x+w/2,y+h+24)],color,4,False)
    f.line([(x+w/2-58,y+h+24),(x+w/2+58,y+h+24)],color,5,False)
    return r

def step(x,y,n,s,color=BLUE,w=430):
    f.ellipse(x,y+5,43,43,color,'none')
    text(x,y+6,43,41,str(n),26,'white',True,'center')
    text(x+59,y,w-59,54,s,33,color,True)

def eye(x,y,s=1,color=PURPLE):
    f.ellipse(x,y,65*s,37*s,'white',color,2)
    f.ellipse(x+22*s,y+8*s,21*s,21*s,color,'none')

def routes(x,y,s=1,color=PURPLE):
    f.line([(x,y+48*s),(x+23*s,y+48*s),(x+23*s,y+18*s),(x+56*s,y+18*s)],color,3)
    f.line([(x+23*s,y+48*s),(x+56*s,y+68*s)],'#B6A9CA',2,True,True)

def frame(x,y,color,label,success=False):
    f.rect(x,y,140,104,'white',color,8,2)
    for j in range(6):
        f.rect(x+8+j*22,y+5,10,7,color,'none',1)
        f.rect(x+8+j*22,y+92,10,7,color,'none',1)
    if success:mail(x+36,y+30,67,44,color)
    else:
        person(x+32,y+24,.63,color);cross(x+88,y+43,.6,color)
    text(x-4,y+114,148,34,label,26,color,True,'center')

# Two visual timescales, with generous room for pictures.
f.rect(28,26,1744,720,'#F2F7FA','none',28)
f.rect(28,792,1744,545,'#F5F1F9','none',28)
text(66,43,1260,58,'一条路走不通，就根据结果换条路',42,INK,True)
f.tag(1450,54,268,'任务内：语义探索','white',BLUE,25)
mail(75,125,52,37,BLUE)
text(148,113,1180,58,'任务：找到差评作者的邮箱',31,INK,True)

# Scene 1: repeated action without new identity evidence.
f.group('scene1-stuck')
step(68,193,1,'点名字，没有找到',BLUE,470)
thought(78,268,156,'还没找到？',RED)
robot(78,378,.9,BLUE,'sad')
s1=screen(240,278,308,241,'顾客列表')
for yy in [340,408]:
    person(258,yy,.44)
    text(298,yy+4,106,45,'Emma',27)
f.rect(402,345,126,41,PR,RED,6,2)
text(413,349,104,34,'改名字',24,RED)
f.rect(402,413,126,41,PB,LINE,6,1)
text(432,417,66,34,'？',27,BLUE,True,'center')
click(444,366)
f.line([(520,471),(550,471),(550,548),(361,548),(361,520)],RED,3.5)
cross(570,477,.9,RED)
text(239,560,336,64,'想看作者资料，\n却只打开了编辑框',24,RED,True,'center')

# Scene 2: visibly change where to seek evidence.
f.group('scene2-change-route')
step(666,193,2,'换到评论页找',GREEN,462)
thought(665,268,162,'去看原评论',GREEN)
robot(665,378,.9,BLUE)
s2=screen(835,278,308,241,'换个信息入口',GREEN)
f.rect(855,345,127,44,PR,'none',7)
text(866,350,103,32,'顾客',26,RED,True,'center')
cross(990,354,.7,RED)
f.rect(855,416,127,44,PG,GREEN,7,2.5)
text(866,421,103,32,'评论',26,GREEN,True,'center')
click(941,441)
f.line([(1018,440),(1046,440),(1046,374),(1112,374)],GREEN,3)
f.rect(1050,331,70,69,'white',GREEN,8,2)
text(1055,337,60,47,'★',38,GOLD,True,'center')
f.line([(1060,387),(1110,387)],GREEN,2,False)
text(832,566,326,43,'改的是查找思路',28,GREEN,True,'center')

# Scene 3: action, observation and a concrete found item.
f.group('scene3-find-evidence')
step(1260,193,3,'执行后，拿到线索',GREEN,470)
s3=screen(1265,278,435,241,'这条差评的详情',GREEN)
f.rect(1286,343,90,73,PG,'none',10)
text(1294,349,73,54,'★',42,GOLD,True,'center')
text(1397,340,273,39,'评分最低的评论',25,MUTED)
person(1394,393,.55,GREEN)
text(1442,392,217,40,'作者 Emma',27,GREEN,True)
mail(1394,452,53,34,GREEN)
f.rect(1460,455,198,29,PG,'none',5)
f.line([(1473,469),(1643,469)],GREEN,3,False)
check(1668,456,.75,GREEN)
text(1280,566,418,43,'评论 → 作者 → 邮箱，关联起来了',26,GREEN,True,'center')

f.group(None)
f.line([(583,393),(635,393)],BLUE,7)
f.line([(1173,393),(1228,393)],GREEN,7)

# A small task-local note carries a concrete lesson, not a field schema.
f.group('local-lesson')
note=f.rect(617,641,1091,76,YELLOW,'#D4BD7E',13,2)
text(635,648,199,58,'本题记住',27,GOLD,True)
text(841,649,675,57,'没获得新信息，就检查原来的思路',27,INK)
text(1532,650,153,55,'换题清空',23,MUTED,False,'right')
f.group(None)
f.line([(470,630),(470,678),(617,678)],GOLD,3,source=s1,target=note)
f.line([(1100,641),(1100,616),(807,616),(807,501)],GOLD,2.6,source=note)

# Export experience only between tasks.
f.line([(1690,607),(1740,607),(1740,765),(49,765),(49,979),(84,979)],PURPLE,3,dash=True)
f.rect(672,745,543,40,'white','none',0)
text(672,746,543,39,'完成训练任务后，回看这些真实经历',26,PURPLE,True,'center')

text(65,812,1320,57,'把做题经历，变成新的协作方式',39,INK,True)
f.tag(1430,824,288,'任务之间：工作流进化','white',PURPLE,23)

# Step 4: concrete recorded events.
f.group('saved-experiences')
step(78,890,4,'留下真实经历',PURPLE,330)
frame(107,981,RED,'哪里卡住')
frame(270,981,GREEN,'找到什么',True)
text(107,1160,305,70,'保留截图、操作\n和看到的结果',27,MUTED,False,'center')

# Step 5: actual visible change is organization, with roles explained by icons.
f.group('candidate-team')
step(486,890,5,'调整协作分工',PURPLE,405)
robot(498,1022,.65,BLUE)
text(478,1137,120,37,'原来的助手',23,MUTED,False,'center')
f.line([(578,1081),(631,1081)],PURPLE,3)
robot(652,998,.56,PURPLE);routes(718,1002,.55)
text(643,1083,130,33,'想路线',25,PURPLE,True,'center')
robot(790,1080,.56,BLUE)
text(765,1165,144,33,'做操作',25,BLUE,True,'center')
robot(650,1166,.56,PURPLE);eye(717,1176,.6)
text(633,1250,142,33,'看结果',25,PURPLE,True,'center')
f.line([(713,1050),(784,1118)],PURPLE,2.5)
f.line([(791,1166),(716,1207)],PURPLE,2.5)
f.line([(653,1176),(634,1142),(634,1066),(648,1066)],PURPLE,2.5)
text(600,952,291,34,'一种候选分工',23,MUTED,False,'center')

# Step 6: paired next-action proposal checks on an identical recorded input.
f.group('same-input-check')
step(945,890,6,'用同一片段检查',PURPLE,419)
mini=f.rect(1067,976,158,82,'white',PURPLE,10,2.5)
f.rect(1080,991,41,49,PB,LINE,4)
f.line([(1131,995),(1210,995)],PURPLE,2,False)
f.line([(1131,1013),(1198,1013)],PURPLE,2,False)
f.line([(1131,1031),(1207,1031)],PURPLE,2,False)
text(1018,938,270,34,'同一张截图 + 历史',23,MUTED,False,'center')
f.line([(1100,1058),(1100,1080),(1025,1080),(1025,1102)],PURPLE,2.5)
f.line([(1190,1058),(1190,1080),(1271,1080),(1271,1102)],PURPLE,2.5)
for xx,lab,c in [(949,'原分工',BLUE),(1195,'新分工',PURPLE)]:
    text(xx,1104,153,34,lab,24,c,True,'center')
    f.rect(xx,1146,153,68,'white',c,9,2)
    text(xx+6,1151,141,57,'下一步\n动作',23,c,True,'center')
text(952,1225,408,62,'检查下一步动作能否执行\n给出动作即停，不实际点击',23,PURPLE,True,'center')

# Step 7: new organization starts on later tasks, never mid-task.
f.group('later-tasks')
step(1409,890,7,'用于下一批任务',PURPLE,330)
for xx,yy in [(1476,976),(1466,986),(1456,996)]:
    f.rect(xx,yy,179,142,'white',PURPLE,10,2)
f.rect(1474,1017,52,44,PB,BLUE,5,1.5)
f.line([(1538,1025),(1617,1025)],PURPLE,2,False)
f.line([(1538,1045),(1605,1045)],PURPLE,2,False)
f.line([(1475,1085),(1615,1085)],LINE,2,False)
f.line([(1475,1110),(1587,1110)],LINE,2,False)
text(1413,1161,316,68,'采用新分工\n或保留原分工',27,PURPLE,True,'center')
f.group(None)
f.line([(422,1075),(467,1075)],PURPLE,4)
f.line([(889,1075),(927,1075)],PURPLE,4)
f.line([(1368,1075),(1406,1075)],PURPLE,4)
f.line([(1648,1082),(1750,1082),(1750,1312),(65,1312),(65,1092),(107,1092)],PURPLE,3,dash=True)
f.rect(1008,1291,513,42,PP,'none',0)
text(1008,1292,513,40,'新的训练经历，再进入下一轮',26,PURPLE,True,'center')

text(66,1351,1670,36,'同一任务内调整查找路线；任务之间调整角色与协作。界面与分工均为机制示意。',24,MUTED,False,'center')
f.export()

caption='图3：交互证据驱动的语义探索与工作流自进化。上半部分用一个简化的顾客身份查找例子，展示点击姓名未获得所需信息后，智能体转向评论详情，通过实际操作建立评论、作者与邮箱的关联；任务内经验帮助后续决策，换题后清空。下半部分展示完成的训练轨迹如何用于提出一种新的角色分工。原流程与候选流程接收相同冻结的真实截图及允许的历史输入，各自生成下一步动作提议，局部检查到该动作提议即停止，零 GUI 执行；随后采用候选或保留原流程，并用于后续训练任务。图中的界面、角色增加与连接均为机制示意，未声称该案例实际产生所画拓扑。基础模型权重保持不变。'
(ROOT/'Figure3-caption.txt').write_text(caption,encoding='utf-8')
(ROOT/'design-notes.txt').write_text('目标：回应用户“完全不懂的人也能看懂”的反馈，将同一机制重绘为图像主导的中文故事板。原版保留。\n表现策略：任务目标＋三个大界面＋同一机器人；红色表示卡住，绿色表示新信息；下方用录像帧、机器人分工、相同输入与动作卡说明自进化。\n未增加A类基线对比。所有图形、文字、连线保留为原生可编辑对象。\n依据：../yz-five-overviews/inputs/METHOD.txt；../../projects/ZH/additive/{agent,memory,evolution,fragments}.py；../../projects/kam-yz-engineering-rerun-20261029/SEMANTIC_MECHANISM_AUDIT_20261030.txt 中历史244案例。\n图中界面为示意，未伪造终端或实际截图。角色拓扑为候选示例，不能解释为该案例真实诱导出的更新。\n保持：任务内经验换题清空；真实训练轨迹驱动图更新；同冻结输入的父图/候选局部下一动作检查，零GUI；新图只在后续任务生效；基础模型权重不变。\n',encoding='utf-8')
