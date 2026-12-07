from engine import *
I='#183342';B='#365E78';T='#24736D';R='#AF554E';PB='#E0EEF6';PG='#E1F0E9';PR='#F8E2DE';PW='#F8EACF'
TITLES=['Evidence to route revision','Conditional experience and applicability','Trace-grounded workflow proposal','Paired verification: what is checked']
class D(Fig):
 def __init__(self,n):
  self.num=n;self.title=TITLES[n-1];self.items=[];self.notes=[]
  self.tx(40,15,2120,65,self.title,42,True)
  self.tx(40,84,2120,42,'SAGE mechanism study  |  Illustrative examples; no empirical outcomes claimed',25,c=B)
 def tx(self,x,y,w,h,s,z=29,b=False,c=I,left=False):
  self.text(x,y,w,h,s,z,c,b,'left' if left else 'center');self.items[-1]['font']='Arial'
 def panel(self,x,y,w,h,title,fill=PB):
  self.rect(x,y,w,h,fill,'#9BB9C7',17,sw=2)
  self.tx(x+14,y+8,w-28,52,title,32,True)
 def card(self,x,y,w,h,title,body='',fill='white',z=28):
  self.rect(x,y,w,h,fill,B,12,sw=2)
  self.tx(x+14,y+8,w-28,46,title,30,True)
  if body:self.tx(x+20,y+62,w-40,h-76,body,z,left=True)
 def ar(self,pts,c=T,dash=False):self.line(pts,c,3,dash)
 def foot(self,s):self.tx(50,1138,2100,50,s,25,c=B)
 def ui(self,x,y,w,h,error=False):
  self.rect(x,y,w,h,'white',B,12);self.rect(x,y,w,42,'#B6D5E3',B,5)
  self.tx(x+15,y+4,w-30,34,'SHOP / Cart — schematic UI',24,True)
  self.rect(x+20,y+70,80,82,PB,'none',5);self.tx(x+115,y+70,w-135,80,'Item A\nQuantity: 1',27,left=True)
  self.rect(x+20,y+h-70,w-40,49,PG,B,8);self.tx(x+25,y+h-66,w-50,40,'Checkout',26,True)
  if error:
   self.rect(x+35,y+170,w-70,90,PR,R,10);self.tx(x+46,y+174,w-92,82,'Item A is out of stock\nCheckout cannot continue',27,c=R)
  else:self.tx(x+20,y+160,w-40,50,'Availability not yet confirmed',25,c=B)

def one():
 f=D(1)
 f.panel(30,154,540,916,'1. Observe the transition')
 f.tx(50,220,500,95,'Goal: buy item A; equivalent\nreplacements explicitly allowed.',28)
 f.ui(60,345,480,295)
 f.ar([(300,640),(300,695)]);f.tx(335,647,200,40,'click Checkout',24)
 f.ui(60,700,480,340,True)
 f.panel(620,154,690,916,'2. Ground the semantic state',PG)
 f.card(645,238,640,215,'vₜ: visible facts + unknowns','Page: cart; item A; quantity 1\nVisible message: out of stock\nUnknown: equivalent item availability',z=29)
 f.card(645,493,640,218,'Δₜ: observed change','Before: no error message\nAction: Checkout was clicked\nAfter: stock error appeared\nSource: illustrative step t / frame t+1',z=28)
 f.card(645,751,640,200,'Σₜ: interaction segments','Cart segment: observe → checkout → error\nBoundary: a later page/dialog change\nKeep step order and source references',z=28)
 f.tx(650,975,630,65,'Converter records observations.\nPlanner interprets the route implications.',26,c=T)
 f.panel(1360,154,810,916,'3. Revise the route',PG)
 f.card(1385,238,760,180,'Route A — premise refuted','Premise: item A can be checked out now\nEvidence: the observed stock error\nDecision: stop repeating the same checkout',PR,29)
 f.ar([(1765,418),(1765,458)])
 f.card(1385,458,760,360,'Route B — test an alternative','Hypothesis: a permitted equivalent is available\nMechanism: search and compare alternatives\nScope: the user-approved replacement criteria\nPlan: inspect candidates → verify stock → choose\nProgress: a matching available item is visible\nReconsider: no candidate satisfies the criteria',PG,29)
 f.ar([(1765,818),(1765,858)])
 f.card(1385,858,760,180,'Next action: inspect, then re-evaluate','New route remains a hypothesis.\nKeep already verified user constraints.\nTask-local experience records the failed premise.',z=28)
 f.ar([(570,870),(620,870)]);f.ar([(1310,600),(1360,600)])
 f.foot('The GUI panels and stock scenario are illustrative; substitute a trace-backed case for an empirical case-study figure.')
 return f

def two():
 f=D(2)
 f.panel(30,160,640,870,'1. Store a conditional record',PB)
 f.card(55,245,590,135,'Evidence eₜ + interpretation dₜ','Checkout produced a visible stock error.',z=27)
 f.ar([(350,380),(350,425)])
 f.card(55,425,590,555,'Illustrative memory record','condition:\n  same item, same cart, stock error visible\nlesson:\n  do not repeat unchanged checkout\navoid_when:\n  stock status or cart contents change\nsource_steps:\n  [step t, screenshot t+1]\n\nScope: current task only',PG,28)
 f.panel(730,160,690,870,'2. Match the current context',PG)
 f.card(755,245,640,155,'Compare the evidence scope','Application / page / object / state\nDo the recorded conditions still hold?',z=29)
 f.card(755,450,640,130,'MATCH','Same cart and same visible stock error',PG,28)
 f.card(755,625,640,130,'CHANGED','Item replaced or stock information updated',PR,28)
 f.card(755,800,640,155,'UNCERTAIN / CONFLICTING','Current screenshot cannot settle applicability\nPreserve uncertainty; seek new evidence',PW,27)
 f.panel(1480,160,690,870,'3. Choose how to use it',PB)
 f.card(1505,450,640,130,'Adopt the lesson','Avoid another identical checkout attempt.',PG,27)
 f.card(1505,625,640,130,'Recheck / revise','Old conclusion cannot be carried over blindly.',PR,27)
 f.card(1505,800,640,155,'Inspect the GUI','Obtain evidence before trusting the record.\nRetry only with a new supported basis.',PW,27)
 for y in [515,690,875]:f.ar([(1395,y),(1505,y)])
 f.ar([(670,335),(730,335)])
 f.card(1505,245,640,155,'Memory informs route selection','Adopt · recheck · revise · evidence-based retry',z=28)
 f.tx(60,1055,2080,65,'Mₜ₊₁ = U(Mₜ, eₜ, dₜ)     |     Task i ends → clear task-local experience → task i+1 starts fresh',31,True,c=T)
 f.foot('Schema fields follow the current SAGE design; the field values above are illustrative, not an extracted runtime record.')
 return f

def three():
 f=D(3)
 f.panel(30,160,555,910,'1. Trace-supported diagnosis',PB)
 f.card(55,250,505,230,'Completed training trajectory','Observation / action / feedback\nIdentify a coordination problem\nAttach specific supporting steps',z=29)
 f.card(55,535,505,380,'Illustrative diagnosis','A route depended on an unverified\ncondition before action dispatch.\n\nCandidate idea:\nintroduce a progress/evidence gate\nand return uncertain cases\nfor further planning.',PW,29)
 f.panel(635,160,920,910,'2. Propose a graph edit',PG)
 f.card(660,245,870,190,'Parent fragment — illustrative')
 for x,lab in [(800,'Planner'),(1390,'Solver')]:
  f.rect(x-85,315,170,65,PB,B,12);f.tx(x-80,320,160,55,lab,29,True)
 f.ar([(885,347),(1305,347)])
 f.tx(800,385,590,38,'Direct route-to-action connection',25)
 f.ar([(1095,435),(1095,480)])
 f.card(660,480,870,280,'Candidate fragment — illustrative',fill=PG)
 for x,lab in [(800,'Planner'),(1090,'Monitor'),(1390,'Solver')]:
  f.rect(x-85,570,170,65,'white',B,12);f.tx(x-80,575,160,55,lab,29,True)
 f.ar([(885,602),(1005,602)]);f.ar([(1175,602),(1305,602)])
 f.tx(1180,536,170,35,'adequate',24,c=T)
 f.ar([(1090,635),(1090,690),(800,690),(800,635)],R,True)
 f.tx(830,697,540,40,'uncertain / stalled → reconsider',26,c=R)
 f.card(660,810,870,220,'Gₖ = (Vₖ, Eₖ, Γₖ)  →  G′ₖ','V: available reasoning / execution nodes\nE: insert or rewire control connections\nΓ: revise branch / activation conditions\nRole configuration and information flow may change.',z=28)
 f.panel(1605,160,565,910,'3. Check and register',PB)
 f.card(1630,250,515,180,'Structure + protocol checks','Node types · references\nBranches · reachability',z=30)
 f.card(1630,485,515,180,'Paired local execution','Same frozen context\nStop at the first action request',z=29)
 f.card(1630,720,515,200,'Adopt or retain','Pass prescribed checks:\nregister a subsequent-task trial\nOtherwise retain parent + diagnostics',PG,27)
 f.ar([(1887,430),(1887,485)]);f.ar([(1887,665),(1887,720)])
 f.ar([(585,650),(635,650)]);f.ar([(1555,650),(1605,650)])
 f.foot('Graph fragments and gate predicates are explanatory pseudocode, not an observed learned version or the serialized runtime schema.')
 return f

def four():
 f=D(4)
 f.panel(30,160,550,850,'1. Freeze the context',PB)
 f.card(55,245,500,360,'One real historical context','Same screenshot\nSame task instruction\nSame decision / request prefix\nSame reconstructed starting state\n\nVerify the historical prefix\nbefore launching each branch.',z=29)
 f.card(55,660,500,275,'What is held constant?','Context and base LLM weights\n\nWhat changes?\nParent vs candidate role workflow',PG,29)
 f.panel(645,160,920,850,'2. Run both workflows',PG)
 f.card(675,245,860,265,'Parent Gₖ','Real model calls → conditional role execution\n→ first GUI action request aₚ\n\nCapture the request and diagnostics; STOP.',PB,31)
 f.card(675,610,860,265,'Candidate G′ₖ','Real model calls → conditional role execution\n→ first GUI action request a꜀\n\nCapture the request and diagnostics; STOP.',PG,31)
 f.ar([(580,420),(610,420),(610,377),(675,377)])
 f.ar([(610,420),(610,742),(675,742)])
 f.tx(700,530,810,55,'No action is sent to the GUI environment',34,True,c=R)
 f.panel(1630,160,540,850,'3. Interpret the evidence',PB)
 f.card(1655,245,490,245,'Can check','Protocol compliance\nExecutable local control flow\nAbility to reach an action request\nRuntime / branch diagnostics',PG,28)
 f.card(1655,535,490,245,'Cannot establish here','Action outcome in the GUI\nWhole-task success\nCandidate superiority\nGeneralization across tasks',PR,28)
 f.card(1655,825,490,150,'Later evaluation','Measure complete-task benefit\nin controlled experiments.',PW,27)
 f.ar([(1565,377),(1630,377)]);f.ar([(1565,742),(1595,742),(1595,377),(1630,377)])
 f.tx(60,1034,2080,70,'Zero GUI rollout ≠ zero total cost     |     Model inference still occurs     |     A passing candidate is a trial version',32,True,c=T)
 f.foot('Both branches may be executable, both may fail, or their action requests may match; no red/green action-quality verdict is implied.')
 return f

def build():
 mx=ET.Element('mxfile',host='app.diagrams.net',type='device');report=[]
 for fn in [one,two,three,four]:
  f=fn();warn=[]
  for o in f.items:
   if o['kind']!='text':continue
   size=o['size'];lines=o['s'].split('\n')
   while True:
    font=ImageFont.truetype('C:/Windows/Fonts/'+('arialbd.ttf' if o['bold'] else 'arial.ttf'),o['size'])
    if max(font.getlength(s) for s in lines)<o['w'] and len(lines)*o['size']*1.24<o['h']+2:break
    o['size']-=1
   if o['size']<23:warn.append({'text':o['s'],'size':o['size']})
  mx.append(f.export());report.append({'figure':f.num,'warnings':warn,'objects':len(f.items)})
 ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-core-mechanisms.drawio',encoding='utf-8',xml_declaration=True)
 (ROOT/'qa.json').write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps(report,indent=2))
if __name__=='__main__':build()
