from engine import *
from PIL import Image

META=[
 ('Triptych architecture',1,'三分区总览：视觉交互／语义探索／工作流进化'),
 ('Two coupled loops',3,'双闭环：上层任务执行，下层训练进化'),
 ('Central reasoning hub',4,'中心辐射：角色图居中，交互与进化环绕'),
 ('Nested adaptation',8,'嵌套结构：任务闭环包裹在训练期更新闭环内'),
 ('Layered architecture',10,'分层架构：视觉、语义、决策、进化四层互联'),
 ('Folded pipeline',11,'折返流水线：从输入到动作，再沿反馈返回'),
 ('Two-wing architecture',13,'双翼构图：执行工作流与进化系统共享活动图'),
 ('Workflow lifecycle',17,'生命周期：训练执行、候选核验与最终冻结贯通'),
 ('Three connected islands',21,'三岛布局：观察、探索、进化组成整体反馈网络'),
 ('Hierarchical overview',28,'层次总览：视觉接口、语义控制、工作流更新')]

class Overview(Fig):
    def __init__(self,n):
        self.num=n; self.title=META[n-1][0]; self.ref=META[n-1][1]; self.items=[]; self.notes=[]
        self.text(40,12,145,46,'SAGE',34,bold=True,serif=True)
        self.text(190,16,1370,38,'Experience-guided semantic exploration with adaptive agent workflows',25,color=INK)
        self.line([(40,70),(1560,70)],'#DCE4EB',1,arrow=False)
    def area(self,x,y,w,h,title,c=BLUE,p=PALEBLUE):
        self.rect(x,y,w,h,p,'none',22)
        self.text(x+20,y+11,w-40,35,title,25,c,True,serif=True)
    def node(self,x,y,w,h,title,body='',c=BLUE,p='white',sz=23):
        self.box(x,y,w,h,title,body,p,c,sz)
    def label(self,x,y,w,s,c=MUTED,sz=18):
        self.text(x,y,w,28,s,sz,c,False,'center')
    def finish(self):
        self.text(40,847,1520,40,'Solid: task execution / evidence  •  Dashed: training-time graph updates  •  Fixed LLM weights  •  Final graph frozen for testing',17,MUTED,align='center')
        return self

def edge(f,pts,c=BLUE,d=False): f.line(pts,c,2.7,d)

def learning_row(f,x,y,w=1460,h=150):
    """Four explicitly connected stages; returns inlet and graph-update outlet."""
    step=(w-90)/4
    data=[('Training trajectories','Completed interactions'),('Candidate workflows','Roles + edges + conditions'),('Matched-context checks','Same input · zero-GUI trial'),('Adopt / retain','Next training task')]
    for i,(a,b) in enumerate(data):
        xx=x+i*(step+30)
        f.node(xx,y,step,h,a,b,PURPLE,sz=21)
        if i<3: edge(f,[(xx+step,y+h/2),(xx+step+30,y+h/2)],PURPLE,True)
    return (x,y+h/2),(x+w,y+h/2)

def fig1():
    f=Overview(1)
    f.area(40,94,310,716,'(a) Visual interaction',BLUE,PALEBLUE)
    f.area(380,94,740,716,'(b) Semantic exploration',GREEN,PALEGREEN)
    f.area(1150,94,410,716,'(c) Workflow evolution',PURPLE,PALEPURPLE)
    f.node(70,169,250,85,'Task goal','Original instructions',BLUE)
    f.screen(92,306,206,134,'GUI environment')
    f.node(70,523,250,110,'Visual evidence','Screenshots + actions\nObserved transitions',BLUE)
    edge(f,[(298,409),(330,409),(330,495),(195,495),(195,523)])
    f.node(420,175,290,110,'Converter','Task-relevant semantics\nState + unknowns',BLUE)
    f.node(770,175,300,110,'Planner','Route hypotheses\nExpected progress',GREEN)
    edge(f,[(320,211),(420,211)])
    edge(f,[(320,578),(363,578),(363,250),(420,250)])
    edge(f,[(710,230),(770,230)],GREEN)
    f.node(770,348,300,100,'Solver','Ground the next action',GREEN)
    edge(f,[(920,285),(920,348)],GREEN)
    f.node(770,515,300,105,'Critic','Inspect action / completion\nRequest evidence or recovery',ORANGE,sz=23)
    edge(f,[(920,448),(920,515)],ORANGE)
    f.node(420,515,290,105,'Monitor','Assess observed progress\nRecord task-local evidence',ORANGE)
    edge(f,[(710,568),(770,568)],ORANGE)
    edge(f,[(565,515),(565,398),(770,398)],ORANGE)
    edge(f,[(565,398),(565,317),(920,317),(920,285)],ORANGE)
    f.ellipse(562,395,6,6,ORANGE,ORANGE,1)
    edge(f,[(770,598),(737,598),(737,687),(55,687),(55,373),(92,373)],BLUE)
    f.label(100,690,600,'Verified action → execute in GUI',BLUE)
    edge(f,[(565,285),(565,515)],BLUE)
    f.node(429,724,640,59,'Active role graph · conditional information flow',c=GREEN,sz=22)
    f.node(1180,173,350,110,'Completed trajectories','Training tasks only',PURPLE)
    f.node(1180,335,350,110,'Candidate workflows','Modify roles, links\nand activation conditions',PURPLE)
    f.node(1180,498,350,120,'Paired local checks','Parent / candidate: same input\nFirst action request; zero GUI',PURPLE,sz=22)
    f.node(1180,676,350,106,'Adopt or retain','Update next-task role graph\nFreeze final graph for test',PURPLE)
    for a,b in [(283,335),(445,498),(618,676)]: edge(f,[(1355,a),(1355,b)],PURPLE,True)
    edge(f,[(1070,568),(1133,568),(1133,228),(1180,228)],PURPLE,True)
    edge(f,[(1180,752),(1069,752)],PURPLE,True)
    f.label(420,644,290,'Raw visual evidence retained',BLUE,17)
    return f.finish()

def fig2():
    f=Overview(2)
    f.area(40,97,1520,425,'Within a task  /  evidence-guided interaction',GREEN,PALEGREEN)
    xs=[70,360,650,940,1230]
    names=[('Goal + screenshot','GUI observation',BLUE),('Converter','Semantic state',BLUE),('Planner','Hypothesis + progress',GREEN),('Solver + Critic','Action / completion',GREEN),('GUI environment','Execute + observe',BLUE)]
    for x,(t,b,c) in zip(xs,names): f.node(x,198,250,112,t,b,c,sz=22)
    for x in xs[:-1]: edge(f,[(x+250,254),(x+290,254)],GREEN)
    f.node(630,365,400,110,'Monitor + local experience','Progress, blockers and supporting evidence',ORANGE,sz=22)
    edge(f,[(1355,310),(1355,420),(1030,420)],ORANGE)
    edge(f,[(630,420),(485,420),(485,310)],ORANGE)
    edge(f,[(830,365),(830,338),(775,338),(775,310)],ORANGE)
    edge(f,[(1355,198),(1355,164),(195,164),(195,198)],BLUE)
    f.label(555,133,480,'New screenshot / observed transition',BLUE)
    f.label(65,366,480,'Raw visual grounding for Solver and Critic',BLUE,19)
    f.area(40,554,1520,255,'Between training tasks  /  adapt the workflow graph',PURPLE,PALEPURPLE)
    learning_row(f,70,638,1460,106)
    edge(f,[(1480,254),(1507,254),(1507,616),(235,616),(235,638)],PURPLE,True)
    edge(f,[(1360,744),(1360,789),(1543,789),(1543,327),(1065,327),(1065,310)],PURPLE,True)
    f.label(180,757,1080,'The adopted graph controls role activation and information flow in the next task',PURPLE,19)
    return f.finish()

def fig3():
    f=Overview(3)
    f.area(40,109,350,660,'Observe & act',BLUE,PALEBLUE)
    f.area(1210,109,350,660,'Learn the workflow',PURPLE,PALEPURPLE)
    f.ellipse(450,151,700,616,PALEGREEN,'#BDCFBE',2)
    f.text(571,165,458,48,'Conditional role graph',28,GREEN,True,'center',True)
    f.node(90,194,250,86,'Task goal',c=BLUE)
    f.screen(99,353,230,148,'GUI environment')
    f.node(81,606,270,106,'Screenshot + feedback','Visual record after action',BLUE,sz=21)
    nodes=[(502,264,260,100,'Converter','State + uncertainties',BLUE),(831,264,260,100,'Planner','Route hypotheses',GREEN),(831,425,260,100,'Solver','Ground actions',GREEN),(831,586,260,100,'Critic','Verify / recover',ORANGE),(502,586,260,100,'Monitor','Task-local evidence',ORANGE)]
    for x,y,w,h,t,b,c in nodes:f.node(x,y,w,h,t,b,c)
    edge(f,[(762,314),(831,314)],GREEN);edge(f,[(961,364),(961,425)],GREEN);edge(f,[(961,525),(961,586)],ORANGE)
    edge(f,[(831,636),(762,636)],ORANGE);edge(f,[(632,586),(632,364)],ORANGE)
    f.text(451,460,165,65,'Progress /\nroute revision',18,ORANGE,align='center')
    edge(f,[(340,237),(417,237),(417,314),(502,314)])
    edge(f,[(351,659),(424,659),(424,340),(502,340)])
    edge(f,[(831,660),(795,660),(795,736),(420,736),(420,427),(329,427)])
    f.label(466,704,297,'Verified GUI action',BLUE)
    edge(f,[(329,470),(365,470),(365,575),(214,575),(214,606)])
    f.node(1239,191,291,105,'Training trajectories','Completed interactions',PURPLE,sz=22)
    f.node(1239,349,291,105,'Candidate graph','Roles / links / conditions',PURPLE,sz=22)
    f.node(1239,508,291,105,'Local trial','Matched input · zero GUI',PURPLE,sz=22)
    f.node(1239,666,291,75,'Adopt / retain',c=PURPLE,sz=22)
    for a,b in [(296,349),(454,508),(613,666)]:edge(f,[(1384,a),(1384,b)],PURPLE,True)
    edge(f,[(1091,636),(1176,636),(1176,244),(1239,244)],PURPLE,True)
    edge(f,[(1239,703),(1159,703),(1159,234),(1000,234),(1000,264)],PURPLE,True)
    f.label(390,787,830,'Raw visual evidence remains accessible to action generation and inspection',BLUE,19)
    return f.finish()

def fig4():
    f=Overview(4)
    f.area(40,100,1520,715,'Training-time adaptation around a complete interaction loop',PURPLE,PALEPURPLE)
    f.node(83,179,310,108,'Completed trajectories','Training evidence',PURPLE)
    f.node(455,179,310,108,'Candidate workflows','Graph structure + conditions',PURPLE,sz=22)
    f.node(827,179,310,108,'Paired local trial','Same frozen context; zero GUI',PURPLE,sz=22)
    f.node(1199,179,310,108,'Adopt / retain','Next-task workflow',PURPLE)
    for x in [393,765,1137]:edge(f,[(x,233),(x+62,233)],PURPLE,True)
    f.area(120,333,1360,412,'Task-local semantic exploration  /  current graph held fixed',GREEN,PALEGREEN)
    items=[(160,'Goal + screenshot','Task / visual state',BLUE),(470,'Converter','Task-relevant semantics',BLUE),(780,'Planner','Route + progress signals',GREEN),(1090,'Solver + Critic','Ground / inspect action',GREEN)]
    for x,t,b,c in items:f.node(x,420,260,105,t,b,c,sz=22)
    for x in [420,730,1040]:edge(f,[(x,472),(x+50,472)],GREEN)
    f.node(1090,616,260,92,'GUI environment','Execute / observe',BLUE,sz=22)
    f.node(629,616,350,92,'Monitor + local evidence','Progress / recovery / new route',ORANGE,sz=22)
    edge(f,[(1220,525),(1220,616)]);edge(f,[(1090,662),(979,662)],ORANGE)
    edge(f,[(629,662),(600,662),(600,525)],ORANGE)
    edge(f,[(804,616),(804,571),(910,571),(910,525)],ORANGE)
    edge(f,[(1090,690),(1058,690),(1058,731),(290,731),(290,525)])
    f.label(335,704,500,'New screenshot + action feedback',BLUE)
    edge(f,[(1354,287),(1409,287),(1409,389),(1220,389),(1220,420)],PURPLE,True)
    edge(f,[(1350,662),(1538,662),(1538,787),(61,787),(61,233),(83,233)],PURPLE,True)
    f.label(319,551,300,'Visual evidence retained',BLUE)
    return f.finish()

def fig5():
    f=Overview(5)
    # Architectural planes; runtime flows down, sensory feedback rises on left,
    # training graph update rises independently on right.
    planes=[(104,155,BLUE,PALEBLUE,'01  VISUAL INTERFACE'),(284,155,GREEN,PALEGREEN,'02  SEMANTIC CONTROL'),(464,155,ORANGE,PALEORANGE,'03  ACTION & EVIDENCE'),(644,155,PURPLE,PALEPURPLE,'04  WORKFLOW EVOLUTION')]
    for y,h,c,p,t in planes:
        f.area(80,y,1440,h,t,c,p)
    f.node(395,142,325,90,'Task goal + screenshot','Current GUI observation',BLUE,sz=22)
    f.node(854,142,325,90,'Converter','Task-relevant semantic state',BLUE,sz=22)
    edge(f,[(720,187),(854,187)])
    f.node(395,323,325,89,'Planner','Route / progress / stop condition',GREEN,sz=22)
    f.node(854,323,325,89,'Monitor + local evidence','Interpret observed transitions',ORANGE,sz=21)
    edge(f,[(1016,232),(1016,271),(557,271),(557,323)],GREEN)
    edge(f,[(854,367),(720,367)],ORANGE)
    f.node(307,505,275,90,'Solver','Generate grounded action',GREEN,sz=23)
    f.node(652,505,275,90,'Critic','Inspect / request evidence',ORANGE,sz=23)
    f.node(997,505,275,90,'GUI environment','Execute and observe',BLUE,sz=23)
    edge(f,[(557,412),(557,450),(444,450),(444,505)],GREEN)
    edge(f,[(582,550),(652,550)],GREEN);edge(f,[(927,550),(997,550)])
    edge(f,[(1134,505),(1134,447),(1016,447),(1016,412)],ORANGE)
    edge(f,[(1134,595),(1134,631),(62,631),(62,188),(395,188)])
    f.label(13,286,55,'',BLUE)
    for x,t,b in [(315,'Trajectories','Completed training tasks'),(621,'Candidates','Role graph updates'),(927,'Checks & adoption','Paired input; zero GUI')]:f.node(x,688,260,87,t,b,PURPLE,sz=22)
    edge(f,[(575,731),(621,731)],PURPLE,True);edge(f,[(881,731),(927,731)],PURPLE,True)
    edge(f,[(444,595),(444,636),(540,636),(540,688)],PURPLE,True)
    edge(f,[(1187,731),(1543,731),(1543,306),(1179,306),(1179,323)],PURPLE,True)
    f.text(1285,748,218,44,'Next-task\nrole activation',17,PURPLE,align='center')
    f.text(1295,510,208,64,'Raw screenshots\nremain accessible',18,BLUE,align='center')
    return f.finish()

def fig6():
    f=Overview(6)
    f.area(40,102,1520,239,'(a) Observe, abstract and plan',BLUE,PALEBLUE)
    f.area(40,371,1520,223,'(b) Execute, inspect and consolidate evidence',GREEN,PALEGREEN)
    f.area(40,628,1520,183,'(c) Evolve the next-task workflow',PURPLE,PALEPURPLE)
    for x,t,b,c in [(80,'Task goal','Original instructions',BLUE),(450,'Screenshot','Current GUI observation',BLUE),(820,'Converter','Semantic state + unknowns',BLUE),(1190,'Planner','Route hypothesis',GREEN)]:f.node(x,188,300,110,t,b,c,sz=23)
    for x in [380,750,1120]:edge(f,[(x,243),(x+70,243)])
    for x,t,b,c in [(1190,'Solver + Critic','Ground / inspect action',GREEN),(820,'GUI environment','Execute / observe',BLUE),(450,'Monitor','Assess observed progress',ORANGE),(80,'Local experience','Conditions + evidence IDs',ORANGE)]:f.node(x,451,300,103,t,b,c,sz=23)
    edge(f,[(1340,298),(1340,451)],GREEN)
    for x in [1190,820,450]:edge(f,[(x,502),(x-70,502)],GREEN)
    edge(f,[(600,451),(600,429),(790,429),(790,354),(1340,354),(1340,298)],ORANGE)
    edge(f,[(970,451),(970,322),(600,322),(600,298)])
    edge(f,[(230,451),(230,432),(56,432),(56,600),(1542,600),(1542,409),(1340,409),(1340,451)],ORANGE)
    learning_row(f,80,702,1410,80)
    edge(f,[(230,554),(230,610),(46,610),(46,685),(230,685),(230,702)],PURPLE,True)
    edge(f,[(1490,742),(1577,742),(1577,150),(1340,150),(1340,188)],PURPLE,True)
    f.label(411,559,660,'Raw screenshots available for action grounding and inspection',BLUE,18)
    return f.finish()

def fig7():
    f=Overview(7)
    f.area(40,106,945,695,'Execution wing  /  task-local semantic exploration',GREEN,PALEGREEN)
    f.area(1025,106,535,695,'Evolution wing  /  training only',PURPLE,PALEPURPLE)
    f.node(76,193,245,95,'Task + screenshot','Goal and visual evidence',BLUE,sz=22)
    f.node(371,193,245,95,'Converter','Task-relevant state',BLUE,sz=22)
    f.node(667,193,278,95,'Planner','Route + expected progress',GREEN,sz=22)
    edge(f,[(321,240),(371,240)]);edge(f,[(616,240),(667,240)],GREEN)
    f.node(667,359,278,95,'Solver','Action grounding',GREEN)
    f.node(667,526,278,95,'Critic','Inspect / supplement / recover',ORANGE,sz=23)
    edge(f,[(806,288),(806,359)],GREEN);edge(f,[(806,454),(806,526)],ORANGE)
    f.screen(100,432,206,134,'GUI environment')
    edge(f,[(806,621),(806,677),(329,677),(329,499),(306,499)])
    edge(f,[(203,432),(203,288)])
    f.node(373,359,244,111,'Monitor','Progress and failures',ORANGE)
    f.node(373,526,244,111,'Local evidence','Conditions + records',ORANGE,sz=22)
    edge(f,[(306,470),(373,415)],ORANGE);edge(f,[(495,470),(495,526)],ORANGE)
    edge(f,[(617,582),(644,582),(644,317),(806,317),(806,288)],ORANGE)
    f.node(146,690,730,66,'Active role graph  ·  controls information flow and activation',c=GREEN,sz=22)
    f.node(1065,193,455,100,'Completed training trajectories','Task outcomes and interaction evidence',PURPLE)
    f.node(1065,359,455,100,'Generate candidate workflows','Modify graph links and activation rules',PURPLE)
    f.node(1065,526,455,111,'Validate candidates','Schema / reachability + same-input local trial\nStop at first action request; zero GUI',PURPLE)
    f.node(1065,690,455,66,'Adopt candidate / retain parent',c=PURPLE,sz=22)
    for a,b in [(293,359),(459,526),(637,690)]:edge(f,[(1292,a),(1292,b)],PURPLE,True)
    edge(f,[(945,573),(1004,573),(1004,243),(1065,243)],PURPLE,True)
    edge(f,[(1065,723),(876,723)],PURPLE,True)
    f.label(370,645,400,'Execute verified GUI action',BLUE,18)
    f.text(88,590,225,57,'Raw screenshots retained\nfor Solver and Critic',17,BLUE,align='center')
    return f.finish()

def fig8():
    f=Overview(8)
    f.area(40,102,1070,482,'Training tasks  /  a complete execution workflow',GREEN,PALEGREEN)
    f.area(1140,102,420,691,'Final test-time workflow',BLUE,PALEBLUE)
    f.node(70,186,215,94,'Goal + image','GUI observation',BLUE,sz=21)
    f.node(327,186,215,94,'Converter','Semantic state',BLUE,sz=21)
    f.node(584,186,215,94,'Planner','Route hypothesis',GREEN,sz=21)
    f.node(841,186,230,94,'Solver + Critic','Act / verify',GREEN,sz=21)
    for x in [285,542,799]:edge(f,[(x,233),(x+42,233)],GREEN)
    f.node(841,389,230,101,'GUI execution','New observation',BLUE,sz=21)
    f.node(479,389,320,101,'Monitor + local evidence','Progress / recovery / revision',ORANGE,sz=21)
    edge(f,[(956,280),(956,389)]);edge(f,[(841,439),(799,439)],ORANGE)
    edge(f,[(639,389),(639,329),(691,329),(691,280)],ORANGE)
    edge(f,[(841,468),(818,468),(818,539),(177,539),(177,280)])
    f.label(250,500,480,'Raw screenshots retained · Graph fixed within task',BLUE,18)
    f.area(40,616,1070,177,'Candidate generation and local verification',PURPLE,PALEPURPLE)
    for x,t,b in [(70,'Trajectory batch','Completed training tasks'),(420,'Graph candidates','Roles / links / conditions'),(770,'Check → adopt / retain','Same-input zero-GUI trial')]:f.node(x,684,306,84,t,b,PURPLE,sz=21)
    edge(f,[(376,726),(420,726)],PURPLE,True);edge(f,[(726,726),(770,726)],PURPLE,True)
    edge(f,[(1071,440),(1095,440),(1095,658),(223,658),(223,684)],PURPLE,True)
    edge(f,[(1076,726),(1122,726),(1122,158),(956,158),(956,186)],PURPLE,True)
    f.node(1171,197,357,92,'Freeze the final graph','After the training split',PURPLE,sz=23)
    f.graph(1210,343,250,160,BLUE,2)
    f.node(1171,568,357,115,'Run unseen test tasks','Same visual interaction loop\nNo workflow updates',BLUE,sz=22)
    edge(f,[(1350,289),(1350,343)],PURPLE,True)
    edge(f,[(1332,495.8),(1332,540),(1350,540),(1350,568)])
    edge(f,[(1076,746),(1128,746),(1128,243),(1171,243)],PURPLE,True)
    f.label(1172,706,355,'C · P · S · M · K = the five roles',BLUE,17)
    return f.finish()

def fig9():
    f=Overview(9)
    f.area(40,110,430,495,'I  Observation & interaction',BLUE,PALEBLUE)
    f.area(520,110,1040,495,'II  Semantic exploration under the active role graph',GREEN,PALEGREEN)
    f.area(235,653,1130,164,'III  Training-time workflow evolution',PURPLE,PALEPURPLE)
    f.node(76,192,358,92,'Task goal','Original instructions',BLUE)
    f.screen(92,354,183,119,'GUI environment')
    f.node(300,360,135,113,'Observe','New\nimage',BLUE,sz=21)
    edge(f,[(275,410),(300,410)])
    f.node(558,192,265,104,'Converter','State + observed transitions',BLUE,sz=22)
    f.node(877,192,265,104,'Planner','Route hypothesis',GREEN)
    f.node(1196,192,325,104,'Solver + Critic','Ground / inspect / recover',GREEN)
    edge(f,[(434,238),(558,238)]);edge(f,[(435,415),(493,415),(493,269),(558,269)])
    edge(f,[(823,244),(877,244)],GREEN);edge(f,[(1142,244),(1196,244)],GREEN)
    f.node(906,407,390,108,'Monitor + local experience','Compare expected and observed progress\nRetain supporting task-local evidence',ORANGE,sz=23)
    edge(f,[(1101,407),(1101,342),(1009,342),(1009,296)],ORANGE)
    edge(f,[(435,448),(906,448)],ORANGE)
    edge(f,[(1358,296),(1358,556),(66,556),(66,410),(92,410)])
    f.label(495,565,720,'Verified GUI action  /  direct screenshot access for Solver and Critic',BLUE,18)
    for x,t,b in [(267,'Trajectories','Completed training tasks'),(632,'Candidate graphs','Roles + links + conditions'),(997,'Check & adopt / retain','Same-context zero-GUI trial')]:f.node(x,722,336,73,t,b,PURPLE,sz=21)
    edge(f,[(603,759),(632,759)],PURPLE,True);edge(f,[(968,759),(997,759)],PURPLE,True)
    edge(f,[(367,473),(367,620),(1360,620),(1360,700),(435,700),(435,722)],PURPLE,True)
    edge(f,[(1333,759),(1543,759),(1543,331),(1430,331),(1430,296)],PURPLE,True)
    return f.finish()

def fig10():
    f=Overview(10)
    f.area(40,105,340,685,'Visual interface',BLUE,PALEBLUE)
    f.area(420,105,720,685,'Semantic control and role coordination',GREEN,PALEGREEN)
    f.area(1180,105,380,685,'Workflow evolution',PURPLE,PALEPURPLE)
    f.node(74,190,272,85,'Task goal',c=BLUE)
    f.screen(99,337,222,145,'GUI environment')
    f.node(74,611,272,114,'Visual evidence','Screenshot + action history\nObserved transitions',BLUE,sz=23)
    edge(f,[(321,450),(357,450),(357,575),(210,575),(210,611)])
    f.node(458,186,644,110,'Converter  →  task-relevant semantic state','Current state · observed changes · unknowns',BLUE,sz=23)
    f.node(458,342,644,110,'Planner  →  evidence-guided route hypotheses','Expected progress · applicability · revision conditions',GREEN,sz=23)
    f.node(458,507,286,111,'Monitor','Progress and task-local\ninteraction evidence',ORANGE)
    f.node(816,507,286,111,'Solver + Critic','Grounded actions\nInspection and recovery',GREEN,sz=23)
    edge(f,[(780,296),(780,342)],GREEN)
    edge(f,[(780,452),(780,478),(959,478),(959,507)],GREEN)
    edge(f,[(744,563),(816,563)],ORANGE)
    edge(f,[(601,507),(601,452)],ORANGE)
    edge(f,[(346,232),(458,232)]);edge(f,[(346,668),(400,668),(400,267),(458,267)])
    edge(f,[(816,592),(775,592),(775,690),(360,690),(360,408),(321,408)])
    f.label(465,650,285,'GUI action + visual feedback',BLUE,18)
    f.node(474,721,612,47,'Active graph: roles, links and activation conditions',c=GREEN,sz=21)
    f.node(1210,188,320,108,'Training trajectories','Completed task interactions',PURPLE,sz=22)
    f.node(1210,347,320,108,'Graph candidates','Update coordination structure',PURPLE,sz=22)
    f.node(1210,506,320,118,'Matched-context trial','Parent vs. candidate\nFirst action request; zero GUI',PURPLE,sz=22)
    f.node(1210,682,320,86,'Adopt / retain','Next-task graph',PURPLE,sz=22)
    for a,b in [(296,347),(455,506),(624,682)]:edge(f,[(1370,a),(1370,b)],PURPLE,True)
    edge(f,[(1102,563),(1161,563),(1161,242),(1210,242)],PURPLE,True)
    edge(f,[(1210,744),(1086,744)],PURPLE,True)
    f.label(484,302,270,'Raw visual evidence retained',BLUE,17)
    return f.finish()

if __name__=='__main__':
    fs=[fun() for fun in [fig1,fig2,fig3,fig4,fig5,fig6,fig7,fig8,fig9,fig10]]
    combined=ET.Element('mxfile',host='app.diagrams.net',type='device'); qa=[]
    for f in fs:
        # Measure true font extents rather than trusting nominal boxes.
        adjustments=[]
        for o in f.items:
            if o['kind']!='text':continue
            old=o['size']
            while o['size']>15:
                fn=Path('C:/Windows/Fonts/georgiab.ttf') if o['serif'] and o['bold'] else (BOLD if o['bold'] else FONT)
                font=ImageFont.truetype(str(fn),o['size'])
                if max(font.getlength(s) for s in o['s'].split('\n'))<=o['w']-3 and len(o['s'].split('\n'))*o['size']*1.24<=o['h']+2:break
                o['size']-=1
            if old!=o['size']:adjustments.append({'id':o['id'],'from':old,'to':o['size'],'text':o['s']})
        combined.append(f.export())
        alltext=' '.join(o['s'] for o in f.items if o['kind']=='text').lower()
        required=['converter','planner','solver','critic','monitor','gui','candidate','trajector','adopt','zero']
        assert all(k in alltext for k in required),(f.num,'missing component')
        qa.append({'figure':f.num,'reference':f.ref,'composition':META[f.num-1][2],'objects':len(f.items),'all_overview_components':True,'font_adjustments':adjustments})
    ET.indent(combined);ET.ElementTree(combined).write(OUT/'SAGE-overview-all-10.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'overview-qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(qa,ensure_ascii=True,indent=2))
