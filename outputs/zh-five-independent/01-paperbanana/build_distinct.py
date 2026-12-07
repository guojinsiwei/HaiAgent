import build as s
from pathlib import Path
import json
s.p.clear()
raw,rect,text,path,circle,screen,graph=s.raw,s.rect,s.text,s.path,s.circle,s.screen,s.graph
raw('<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="1100" viewBox="0 0 1800 1100"><title>ZH: From interaction evidence to semantic routes</title><defs><marker id="arrow" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8Z" fill="#537f8c"/></marker><marker id="warm" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8Z" fill="#a78358"/></marker></defs><rect width="1800" height="1100" fill="white"/>')
text('title',900,55,'ZH: From Interaction Evidence to Semantic Routes',35,bold=True)
text('sub',900,92,'A task-local reasoning diamond, coupled to evidence-driven workflow revision',23,color='#617b87')
# A large semantic diamond is the visual center. Its interior is a logical
# capability sketch, not a fixed role invocation chain.
raw('<path id="semantic-diamond" d="M760,135 Q790,115 820,135 L1175,420 Q1200,445 1175,470 L820,750 Q790,773 760,750 L405,470 Q380,445 405,420 Z" fill="#eef5fb" stroke="#a8c4d9" stroke-width="2"/>')
text('diamond-heading',790,210,'SEMANTIC EXPLORATION',24,color='#3f6884',bold=True)
text('state-title',790,285,'Task-relevant state',27,bold=True)
text('state-fields',790,322,'Visible facts  /  Unknown conditions',21)
path('state-down','M790,341 V380',sw=2)
circle('route-root',790,405,10,'#b8d7ce')
path('branch-a','M780,405 L660,448 H610',color='#a78358',sw=2)
path('branch-b','M800,405 L919,448 H972',sw=2)
text('route-a',582,476,'Stalled premise',23,color='#956e4a',bold=True)
text('route-a-note',582,508,'abandon / revise',21,color='#956e4a')
text('route-b',997,476,'Revised premise',23,color='#476f5b',bold=True)
text('route-b-note',997,508,'select a route',21,color='#476f5b')
path('revised-to-action','M985,526 Q932,590 820,590 H790 V621',sw=2)
text('action-title',790,659,'One visible action',27,bold=True)
text('action-fields',790,692,'Progress signal + abandon condition',19)
text('roles-note',790,736,'Capabilities activated by the current Graph',17,color='#617b87')
# Input enters the diamond horizontally; environment receives the next action.
screen('input',100,281)
text('input-title',158,241,'Task + screenshot',25,bold=True)
text('input-note',158,404,'Goal and visible context',20)
path('input-state','M217,320 H334 V289 H600')
screen('gui',1355,719)
text('gui-title',1413,690,'GUI environment',26,bold=True)
text('gui-note',1413,843,'Click · type · navigate',21)
path('action-gui','M950,646 H1275 V759 H1355')
text('execute-label',1190,636,'execute',19,color='#537f8c')
# Evidence fans out from the observed GUI into immediate progress and local
# lessons. The long lower return line is a task interaction, not a memory bank.
path('feedback','M1471,759 H1500 V916 H50 V696 H260')
text('feedback-label',1077,902,'next screenshot + execution feedback',21,color='#537f8c')
circle('progress-icon',292,696,32,'#fff2df','#b49a75')
text('progress-mark',292,706,'?',31,color='#9b7851',bold=True)
text('progress-heading',292,759,'Progress judgment',25,bold=True)
text('progress-states',292,792,'progress / stalled / uncertain',20)
path('monitor-state','M324,696 H373 V610 H450 V573 H460',sw=2)
text('revise-state',452,627,'inspect evidence',18,color='#537f8c')
rect('local-memory',70,470,270,112,'#eaf4e9','#94b29a',16)
text('local-heading',205,507,'Task-local lessons',24,bold=True)
text('local-detail',205,540,'condition · lesson · exceptions',18)
text('reset',205,565,'Reset for each new task',17,color='#55775a')
path('local-extract','M260,664 V605 H205 V582',sw=2)
path('local-reuse','M340,510 H398 V370 H642',sw=2)
text('reuse',444,358,'conditional reuse',18,color='#55775a')
# The right-hand scientific tree shows a paired parent/candidate comparison,
# with real input shared by the two branches. No optimization score is implied.
text('tree-heading',1465,161,'WORKFLOW REVISION',24,color='#8c6845',bold=True)
text('tree-subtitle',1465,193,'Completed training traces',21,color='#8c6845')
path('training-tree','M1512,759 H1746 V226 H1465 V252','#a78358',True,True,2)
text('train-only',1684,681,'training only',18,color='#8c6845')
graph('parent',1270,270)
# graph() fourth parameter is absent; scale-free miniature role graph.
text('parent-label',1340,387,'Parent Graph',22,bold=True)
graph('candidate',1540,270)
text('candidate-label',1610,387,'Candidate Graph',22,bold=True)
path('propose','M1413,299 H1515','#a78358',True,True,2)
text('propose-tag',1465,283,'propose',17,color='#8c6845')
text('changed',1610,416,'roles · gates · flow',18,color='#8c6845')
path('parent-check','M1340,402 V450 L1440,485','#a78358',True,True,2)
path('candidate-check','M1610,431 V450 L1510,485','#a78358',True,True,2)
rect('check',1284,487,384,104,'#fff5e7','#c4a478',14)
text('check-head',1476,518,'Same-input fragment check',23,bold=True)
text('check-body',1476,548,'Frozen real prefix · next action only\nZero GUI rollout',18)
path('verified','M1476,591 V628','#a78358',True,True,2)
circle('accepted',1476,643,15,'#dcebd4','#8caa7b')
text('accepted-label',1550,650,'Accepted version',20,bold=True,anchor='start')
# Version binding attaches to the diamond as a whole at the NEXT task.
path('next-task','M1461,643 H1400 V613 H1225 V235 H1115 L1004,307','#a78358',True,True,2.5)
text('next-task-label',1150,220,'bind next task',18,color='#8c6845')
text('graph-weight',1435,961,'Graph fixed during each task · base LLM weights fixed',19,color='#617b87')
text('caption',900,1017,'Local interaction evidence revises a semantic route; completed training evidence revises the workflow.',24)
text('legend',900,1055,'C: Converter   P: Planner   M: Monitor   S: Solver. Role topology is illustrative; the initial Graph may contain Solver only.',18,color='#617b87')
raw('</svg>')
# Correct role-graph call is deliberately kept native and unscaled.
(s.B/'ZH-PaperBanana.svg').write_text(''.join(s.p),encoding='utf-8')
note=json.loads((s.B/'design-note.json').read_text(encoding='utf-8'))
note['design']='Semantic reasoning diamond with rejected/selected route fork, flanked by input/local evidence fan-in and a paired parent/candidate workflow revision tree. No orbital center or bottom evolution ribbon.'
note['independent_choices']=['Large semantic diamond','Asymmetric evidence fan-in on left','Paired graph evaluation tree on upper right','Visible GUI feedback stretched below the figure','No repeated three-panel or orbital layout']
(s.B/'design-note.json').write_text(json.dumps(note,indent=2),encoding='utf-8')

