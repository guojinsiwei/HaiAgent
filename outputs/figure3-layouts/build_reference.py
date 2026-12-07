from common import *

f=Fig()
navy='#243C61';blue='#4D7DA3';purple='#7961AB';green='#328574';gold='#B28B32'
f.rect(25,65,1080,865,'white',navy,90,2.5,True)
f.text(68,85,700,50,'(a) Semantic exploration',36,navy,True)
f.text(1190,85,750,50,'(b) Workflow self-evolution',36,navy,True)
# The task boundary and fixed workflow enclose the task-local loop.
task=f.rect(410,155,340,74,PB,navy,0,3)
f.text(425,163,310,55,'Task description',30,navy,True,'center')
f.rect(65,270,790,485,'white',navy,60,3)
f.text(92,284,280,64,'Agentic workflow',28,navy,True)
f.text(95,330,250,50,'Fixed within a task',24,MUTED)
state=f.rect(440,290,310,86,PB,blue,13,3)
f.text(452,301,286,60,'Semantic state',29,blue,True,'center')
route=f.rect(440,443,310,90,PP,purple,13,3)
f.text(452,453,286,64,'Route hypothesis',29,purple,True,'center')
execute=f.rect(440,603,310,90,PG,green,13,3)
f.text(450,613,290,64,'Execute & observe',28,green,True,'center')
f.line([(580,229),(580,290)],navy,2.8,source=task,target=state)
f.line([(595,376),(595,443)],blue,2.8,source=state,target=route)
f.text(625,391,190,35,'Goal + evidence',24,MUTED)
f.line([(595,533),(595,603)],purple,2.8,source=route,target=execute)
f.text(625,551,170,35,'Test the route',24,MUTED)
# Short local learning loop; memory is reset at every task boundary.
mem=f.rect(105,421,265,186,PY,gold,20,3)
f.text(118,438,239,68,'Task-local\nexperience',28,gold,True,'center')
f.text(120,523,235,64,'Condition · lesson\nException · source',24,INK,False,'center')
f.line([(370,480),(440,480)],gold,2.8,source=mem,target=route)
f.text(370,440,70,32,'reuse',24,gold,align='center')
f.line([(440,651),(238,651),(238,607)],gold,2.8,source=execute,target=mem)
f.text(250,660,185,35,'Record evidence',24,gold)
f.line([(750,638),(812,638),(812,333),(750,333)],blue,2.8,source=execute,target=state)
f.text(677,711,130,32,'Revise state',24,blue)
# Explicit environment interface with distinct action and evidence paths.
env=f.ellipse(900,280,180,465,PB,navy,3)
f.text(908,462,164,90,'GUI\nEnvironment',25,navy,True,'center')
f.line([(750,675),(880,675),(915,675)],green,2.8,source=execute,target=env)
f.text(850,631,65,36,'act',24,green,align='center')
f.line([(930,350),(870,350),(870,252),(595,252),(595,290)],blue,2.8,target=state)
f.text(760,209,260,35,'Observation / feedback',24,blue)
f.rect(85,795,970,91,PB,'none',14)
f.text(105,803,930,36,'Example: identify a review’s author',25,navy,True)
f.text(105,844,930,35,'Profile → inline edit only → revise route → review detail → author',24,INK)
# Completed traces: three overlapping sheets, not implementation code.
for x,y,title in [(1210,165,'Completed training task 1'),(1285,205,'Completed training task 2'),(1360,245,'Completed training task n')]:
    f.rect(x,y,480,150,'white',navy,2,2.5)
    f.text(x+18,y+12,445,35,title,25,navy,True)
    f.line([(x+18,y+58),(x+460,y+58)],LINE,1.5,False)
    f.text(x+18,y+70,445,65,'Actions · observations\nExecuted source steps',24,MUTED)
f.line([(1105,310),(1160,310),(1160,205),(1210,205)],purple,2.8,dash=True)
f.text(1110,352,190,62,'After task\ncompletion',24,purple,align='center')
# Converging funnel reproduces the reference's visual hierarchy.
f.line([(1200,422),(1935,422),(1620,495),(1620,521),(1530,521),(1530,495),(1200,422)],navy,3,False)
f.text(1395,431,345,42,'Evidence aggregation',25,navy,True,'center')
f.line([(1575,521),(1575,551),(1370,551),(1370,578)],purple,2.8)

def box(x,y,title,body,c,fill):
    k=f.rect(x,y,350,145,fill,c,22,2.8)
    f.text(x+18,y+12,314,40,title,26,c,True)
    f.text(x+18,y+62,314,65,body,24,INK)
    return k
a=box(1195,578,'1  Propose role graph','Training traces\n→ candidate workflow',purple,PP)
b=box(1590,578,'2  Paired fragment check','Parent vs. candidate\nSame frozen real input',blue,PB)
c=box(1590,774,'3  Select workflow','Adopt candidate\nor retain parent',green,PG)
d=box(1195,774,'4  Run later tasks','Bind the selected graph\nat the next task',gold,PY)
f.line([(1545,650),(1590,650)],purple,2.8,source=a,target=b)
f.line([(1765,723),(1765,774)],blue,2.8,source=b,target=c)
f.line([(1590,847),(1545,847)],green,2.8,source=c,target=d)
# The gold task-boundary return closes the full evolution loop.
# Bind only at task boundary, and collect new trajectories in subsequent tasks.
f.line([(1370,919),(1370,963),(44,963),(44,192),(410,192)],gold,2.8,dash=True,source=d,target=task)
f.rect(415,943,750,42,'white','none',0)
f.text(425,945,730,38,'Selected graph → next task → new training traces',26,gold,True,'center')
f.text(70,1002,1880,38,'Task-local experience resets each task  ·  Model weights fixed  ·  Fragment check: next action only, zero GUI execution',24,MUTED,align='center')
dest=f.save('07-reference-modular','参考图式左右分区',2000,1060)
(dest/'design-notes.txt').write_text('Preview design based on the user-attached AgentSquare Figure 2 layout. Original project content adapted from ../02-central-orbit/Figure3.svg and build_orbit.py. Left: semantic state, route, execution, task-local experience, GUI feedback. Right: completed traces, proposal, frozen-input fragment check, selection, later training tasks. No numerical performance claims. Native SVG and drawio objects are editable. The four right-hand blocks follow a clockwise path. Dashed gold return binds the selected graph at the next task. After completing subsequent tasks, new traces feed the next evolution cycle. This is a layout preview, not a venue-sized final figure.',encoding='utf8')

