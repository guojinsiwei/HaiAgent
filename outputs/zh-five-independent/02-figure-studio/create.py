from pathlib import Path
import runpy,json
B=Path(__file__).resolve().parent
S=runpy.run_path(str(B.parent.parent/'yz-five-overviews/build_vectors.py'))['SVG']
s=S('zh-studio',1700,1120,'ZH: a configurable role-graph agent')
s.text('title',45,58,'ZH: A Configurable Role-Graph Agent',38,'#39276e',600)
s.text('subtitle',45,96,'Task-local semantic exploration inside an evolving workflow',23,'#6d6582')
# Observation, route, action, feedback form a ring around the role graph.
s.parts.append('<ellipse cx="850" cy="540" rx="432" ry="257" fill="#f5effd"/>')
s.path('obs-action','M1150,218 C1310,218 1468,240 1468,330','#9b86cb',4)
s.path('action-env','M1468,465 V524','#9b86cb',4)
s.path('env-feedback','M1468,688 C1468,775 1330,802 1210,802','#86b698',4)
s.path('feedback-route','M500,802 C247,802 205,735 205,650','#86b698',4)
s.path('route-observation','M205,345 C205,212 355,200 535,200','#9b86cb',4)
s.module('observation',535,140,615,135,'Observation + task goal','Visible facts  /  uncertain conditions','#f7f9fe','#9a94c7',27,23)
s.screenshot('observation-screen',1035,168,90,75)
s.module('routes',45,345,330,305,'Semantic route','Hypothesis + steps\n\nExpected progress signal\n\nCondition to abandon','#faf7ff','#9a82c3',27,23)
s.module('action',1320,330,320,135,'One GUI action','Click  /  type  /  hotkey','#f3f9f5','#88a894',27,22)
s.module('environment',1320,524,320,164,'GUI environment','Action → next screenshot','#f7f9fe','#8ca6be',27,21)
s.screenshot('env-screen',1438,600,158,66)
s.parts=[p for p in s.parts if not any(k in p for k in ['observation-screen-row1','observation-screen-row2','env-screen-row1','env-screen-row2'])]
s.module('feedback',500,748,710,132,'Feedback + conditional lessons','Monitor: progress / stalled / uncertain\nRemember: condition · lesson · avoid_when · source_steps','#f3faf5','#83a68f',27,21)
s.text('reset',880,870,'Task-local; reset each task',18,'#50775c')
# The graph island is a capability illustration, not a mandatory role chain.
s.rect('graph-island',455,325,790,360,'#ffffff','#9f8ac9',55)
s.text('graph-heading',850,366,'Versioned role graph',30,'#513d83',600,'middle')
s.text('graph-note',850,398,'Configurable roles, gates and information flow',20,'#6d6582',anchor='middle')
for i,(x,y,role,fill) in enumerate([(585,515,'Converter','#e9e3fa'),(850,462,'Planner','#e8effd'),(1115,515,'Solver','#e1f2eb'),(990,610,'Monitor','#dfeef8'),(705,610,'Remember','#f4edce')]):
 s.rect('role-'+str(i),x-88,y-28,176,56,fill,'#aa9bc7',28)
 s.text('role-name-'+str(i),x,y+8,role,24,'#3e3857',600,'middle')
s.path('capability1','M673,499 L762,472','#b6a5d0',1.8,True)
s.path('capability2','M938,472 L1027,499','#b6a5d0',1.8,True)
s.path('capability3','M1080,543 L1020,582','#b6a5d0',1.8,True)
s.path('capability4','M902,610 H793','#b6a5d0',1.8,True)
s.path('capability5','M650,582 L605,543','#b6a5d0',1.8,True)
s.text('capability-caption',850,666,'Illustrative topology · base model weights fixed',19,'#6d6582',anchor='middle')
s.path('observed-input','M850,275 V325','#9280b4',2)
s.path('route-input','M375,503 H455','#9280b4',2)
s.path('action-output','M1245,440 H1280 V400 H1320','#9280b4',2)
s.path('local-input','M850,748 V685','#739d81',2)
# Evolution is a separate, small lower ribbon so it does not compete with inner loop.
s.rect('evolution-zone',45,929,1595,144,'#f9f7fc','#c5b7d9',18)
s.text('evolution-label',65,961,'AFTER TRAINING TASKS',20,'#6b528f',600)
for id,x,w,title,body in [('traces',65,280,'Completed traces','Recorded real interactions'),('propose',410,300,'Graph proposal','Roles · gates · information flow'),('verify',780,405,'Paired fragment check','Same real prefix; next action only'),('bind',1255,360,'Accepted graph','Bind at the next task')]:
 s.text(id+'title',x,1007,title,24,'#473360',600)
 s.text(id+'body',x,1042,body,18,'#6d6582')
for i,(a,b) in enumerate([(335,395),(710,765),(1185,1240)]):s.path('evolve'+str(i),f'M{a},1000 H{b}','#9b86cb',2,True)
s.path('train-records','M1210,830 H1280 V918 H200 V974','#b4a7c7',2,True)
s.text('verification-limit',48,1104,'Fragment verification checks local executability with zero GUI rollout; it does not measure full-task improvement.',18,'#6d6582')
s.save(B/'ZH-role-island.svg')
(B/'design-note.json').write_text(json.dumps({'skill':'paper-framework-figure-studio-pro','candidate':'S5-F01','independent_design':'Central role-graph island surrounded by an observation/action/feedback orbit; route and lesson cutaways; smaller evolution ribbon.','generated_reference':'composition-reference.png','source_fidelity_fixes':['Role topology is explicitly illustrative and conditional.','No offline-only claim; update follows training tasks.','No cross-task memory or unsupported gain claims.'],'user_override':'one candidate, direct intermediate completion, editable final vector'},indent=2),encoding='utf-8')
