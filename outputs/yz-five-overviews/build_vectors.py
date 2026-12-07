from pathlib import Path
from html import escape
import json

BASE=Path(__file__).resolve().parent
class SVG:
 def __init__(self,slug,w,h,title,paper='#ffffff',font='Arial, Helvetica, sans-serif'):
  self.slug=slug;self.w=w;self.h=h;self.font=font;self.parts=[f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="{slug}-title {slug}-desc"><title id="{slug}-title">{escape(title)}</title><desc id="{slug}-desc">YZ links a within-task semantic exploration loop and task-local experience to evidence-driven workflow updates for subsequent tasks.</desc><defs><marker id="{slug}-arrow" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L8,4 L0,8 Z" fill="#34485a"/></marker></defs><rect x="0" y="0" width="{w}" height="{h}" fill="{paper}"/>']
 def rect(self,id,x,y,w,h,fill='white',stroke='#34485a',r=12,dash=False,sw=2):
  self.parts.append(f'<rect id="{id}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'+(' stroke-dasharray="8 6"' if dash else '')+'/>')
 def text(self,id,x,y,lines,size=24,color='#243746',weight=400,anchor='start',family=None):
  lines=lines.split('\n') if isinstance(lines,str) else lines
  self.parts.append(f'<text id="{id}" x="{x}" y="{y}" font-family="{family or self.font}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">'+''.join(f'<tspan x="{x}" dy="{0 if i==0 else round(size*1.35,1)}">{escape(line)}</tspan>' for i,line in enumerate(lines))+'</text>')
 def path(self,id,d,color='#34485a',sw=2.4,dash=False,arrow=True):
  self.parts.append(f'<path id="{id}" d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round"'+(' stroke-dasharray="8 6"' if dash else '')+(f' marker-end="url(#{self.slug}-arrow)"' if arrow else '')+'/>')
 def circle(self,id,cx,cy,r,fill='#ffffff',stroke='#34485a',sw=2):
  self.parts.append(f'<circle id="{id}" cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
 def begin(self,id,label):self.parts.append(f'<g id="{id}" aria-label="{escape(label)}">')
 def end(self):self.parts.append('</g>')
 def label(self,id,x,y,text,size=20,fill='#ffffff',color='#34485a'):
  w=len(text)*size*.54+20;self.rect(id+'-mask',x-w/2,y-size,w,size+8,fill,'none',3,sw=0);self.text(id,x,y,text,size,color,anchor='middle')
 def module(self,id,x,y,w,h,title,body='',fill='white',stroke='#34485a',title_size=26,body_size=23):
  self.begin(id,title);self.rect(id+'-box',x,y,w,h,fill,stroke);self.text(id+'-label',x+20,y+36,title,title_size,weight=600)
  if body:self.text(id+'-detail',x+20,y+72,body,body_size)
  self.end()
 def graph(self,id,x,y,small=False):
  r=16 if small else 22;step=90 if not small else 62
  self.path(id+'-edge1',f'M{x+r},{y} H{x+step-r}',sw=1.8)
  self.path(id+'-edge2',f'M{x+step+r},{y} H{x+2*step-r}',sw=1.8,dash=True)
  for i,label in enumerate(['S','P','M']):
   self.circle(id+str(i),x+i*step,y,r,'#ffffff');self.text(id+'t'+str(i),x+i*step,y+7,label,19,weight=600,anchor='middle')
 def screenshot(self,id,x,y,w,h):
  self.rect(id+'-screen',x,y,w,h,'#ffffff','#607b8b',5);self.path(id+'-bar',f'M{x},{y+24} H{x+w}',sw=1,arrow=False)
  for i in range(3):self.circle(id+'-dot'+str(i),x+12+i*12,y+12,3,'#b5c8d3','#b5c8d3',1)
  self.rect(id+'-sidebar',x+10,y+36,w*.27,h-48,'#e8f1f6','none',2,sw=0)
  self.rect(id+'-content',x+w*.34,y+36,w*.58,h-48,'#f6f9fb','none',2,sw=0)
  for i in range(3):self.path(id+'-row'+str(i),f'M{x+w*.40},{y+50+i*20} H{x+w*.84}',color='#b3c7d1',sw=3,arrow=False)
 def finish(self):return ''.join(self.parts)+'</svg>'
 def save(self,path):path.write_text(self.finish(),encoding='utf-8')

def paperbanana():
 s=SVG('yz-paperbanana',1600,960,'YZ: Semantic Exploration and Adaptive GUI Workflows')
 s.text('title',52,60,'YZ: Semantic Exploration and Adaptive GUI Workflows',36,weight=600)
 s.rect('runtime-zone',40,136,1520,520,'#edf5fd','#78a5c9',18)
 s.text('runtime-zone-label',64,176,'WITHIN-TASK EXPLORATION',24,'#23587e',600)
 s.rect('learning-zone',40,708,1520,216,'#fff4e9','#c58b54',18,True)
 s.text('learning-zone-label',64,744,'WORKFLOW ADAPTATION',24,'#82542d',600)
 # Evidence and control arrows precede modules.
 s.path('observation', 'M312,350 H400');s.label('observation-label',354,326,'input',18,'#edf5fd')
 s.path('selected-action','M960,300 H1190');s.label('action-label',1075,279,'one GUI action',20,'#edf5fd')
 s.path('next-view','M1430,300 H1516 V104 H20 V350 H72');s.label('next-view-label',1180,96,'next screenshot',21)
 s.path('execution-feedback','M1310,420 V450')
 s.path('revise-route','M1190,500 H1016 V432 H960');s.label('revision-label',1080,487,'revise route',19,'#edf5fd')
 s.path('extract-local','M1260,550 V624 H920 V584 H880');s.label('extract-label',1110,615,'executed steps',19,'#edf5fd')
 s.path('reuse-local','M680,532 V500');s.label('retrieve-label',755,520,'local lessons',18,'#edf5fd')
 s.path('trace-to-proposal','M1400,550 V776',dash=True);s.text('trace-label',1420,678,['completed','training traces'],19)
 s.path('candidate-edge','M1120,832 H1020',dash=True);s.label('candidate-label',1070,816,'candidate',18,'#fff4e9')
 s.path('accepted-edge','M640,832 H500',dash=True);s.label('accepted-label',570,816,'accept',18,'#fff4e9')
 s.path('next-task-graph','M320,776 V684 H360 V440 H400',dash=True);s.label('next-task-label',438,690,'next task',19)
 s.begin('goal-and-view','Task goal and screenshot');s.text('goal-label',80,230,'Task goal + screenshot',25,weight=600);s.screenshot('input-ui',72,270,240,170);s.text('view-note',80,476,'Visible observations only',20);s.end()
 s.begin('semantic-explorer','Semantic exploration');s.rect('semantic-explorer-box',400,204,560,296,'#ffffff','#4489b5',16);s.text('explore-title',424,245,'Semantic exploration',30,'#23587e',600)
 s.rect('semantic-state-box',424,272,224,112,'#e8f2fb','none',7,sw=0);s.text('semantic-state',440,302,'Semantic state',23,weight=600);s.text('semantic-fields',440,334,['facts + unknowns','current conditions'],20)
 s.text('hypothesis-title',680,302,'Route hypotheses',23,weight=600)
 s.path('route-a-edge','M688,338 H744',sw=1.8);s.text('route-a',758,345,'A: abandon',20,'#8b5f64')
 s.path('route-b-edge','M688,370 H744',sw=1.8);s.text('route-b',758,377,'B: revise + select',20,'#2e7159')
 s.graph('active-graph',462,440,True);s.text('graph-note',660,429,['Progress / abandon conditions','Graph-controlled roles','S: Solver  P: Planner  M: Monitor'],17)
 s.end()
 s.module('gui-execution',1190,240,240,180,'GUI execution','Click / type / hotkey\nOne visible action','#ffffff','#4489b5',25,22)
 s.module('progress-monitor',1190,450,260,100,'Progress monitor','progress / stalled / uncertain','#ffffff','#4489b5',24,18)
 s.module('task-local-memory',480,532,400,100,'Task-local experience','condition · lesson · avoid_when','#edf8ed','#6f9e76',26,21)
 s.text('memory-reset',500,628,'Executed-step provenance · reset each task',18,'#3f6847')
 s.module('workflow-proposal',1120,776,360,112,'Propose role graph','Topology · gates · information flow','#fffaf5','#bb8958',25,20)
 s.module('fragment-check',640,776,380,112,'Paired real-fragment check','Parent / candidate · same real input\nNext action only · zero GUI rollout','#fffaf5','#bb8958',24,19)
 s.begin('approved-graph','Approved workflow');s.rect('approved-box',140,776,360,112,'#fffaf5','#bb8958');s.text('approved-title',160,812,'Approved workflow',26,weight=600);s.graph('approved-graph-motif',190,854,True);s.text('approved-note',348,860,'versioned',19);s.end()
 s.text('legend',60,950,'Solid: within-task interaction     Dashed: workflow update for a subsequent task     Base model weights stay fixed',19)
 s.save(BASE/'01-paperbanana/YZ-PaperBanana-editable.svg')

def studio():
 s=SVG('yz-studio',1600,1020,'YZ: A Two-Timescale GUI Agent')
 s.text('title',48,60,'YZ: A Two-Timescale GUI Agent',38,weight=600)
 s.rect('execution-zone',40,126,1520,568,'#ffffff','#566e7c',12)
 s.text('runtime-heading',64,166,'01  WITHIN-TASK SEMANTIC EXPLORATION',24,'#275f79',600)
 s.rect('learning-zone',40,778,1520,196,'#fff8f0','#aa805b',12)
 s.text('learning-heading',64,816,'02  EVIDENCE-DRIVEN WORKFLOW EVOLUTION',24,'#815736',600)
 s.path('goal-to-agent','M320,294 H392');s.label('goal-edge-label',354,274,'input',18)
 s.path('agent-to-gui','M656,626 V718 H200 V578');s.label('gui-edge-label',425,709,'one GUI action',20)
 s.path('feedback-to-agent','M72,530 H56 V660 H374 V600 H392');s.label('feedback-label',244,653,'progress feedback',20)
 s.path('evidence-to-local','M1112,292 H1192');s.label('evidence-label',1152,270,'evidence',18)
 s.path('local-to-route','M1192,460 H1112');s.label('local-route-label',1152,441,'reuse',18)
 s.path('trace-to-learner','M180,578 V758 H312 V900 H336',dash=True)
 s.path('proposal-check','M656,892 H744',dash=True);s.label('proposal-edge-label',700,875,'candidate',17,'#fff8f0')
 s.path('check-accept','M1200,892 H1280',dash=True);s.label('accept-edge-label',1240,875,'accept',17,'#fff8f0')
 s.path('approved-next-task','M1432,852 V742 H1040 V626',dash=True);s.label('next-task-label',1232,732,'bind next task',21)
 s.begin('task-input','Task goal and observed GUI');s.text('task-title',72,216,'Task goal + current view',24,weight=600);s.screenshot('task-view',72,244,248,144);s.end()
 s.begin('gui-environment','GUI environment');s.text('environment-title',80,430,'GUI environment',25,weight=600);s.screenshot('gui-view',72,454,248,124);s.end()
 s.begin('semantic-agent','Semantic exploration and configurable role graph');s.rect('agent-hero',392,204,720,422,'#edf6fb','#4f849e',38)
 s.text('agent-title',426,246,'Semantic exploration',31,'#245d79',600)
 s.text('role-caption',426,279,'A versioned graph activates the required reasoning roles',20)
 s.graph('role-topology',470,330,True);s.text('role-topology-note',680,324,['Illustrative, conditional role topology','S: Solver  P: Planner  M: Monitor'],18)
 s.rect('state-strip',426,370,652,54,'#ffffff','#a5c7d9',6);s.text('state-fields',444,405,'Semantic state:  visible facts  |  uncertain conditions',22)
 s.text('route-caption',426,466,'Compare and revise route hypotheses',24,weight=600)
 s.rect('route-a',446,488,266,70,'#f4eff0','#ba999c',6);s.text('route-a-label',464,516,['Route A: stalled premise','abandon this direction'],19,'#7b5256')
 s.rect('route-b',752,488,326,70,'#edf7f0','#8eaf98',6);s.text('route-b-label',772,516,['Route B: revised premise','select the next visible action'],19,'#37684b')
 s.path('a-to-b','M712,524 H752',sw=1.8);s.text('action-exit-label',426,598,'Progress signal + abandon condition guide the next action',21)
 s.end()
 s.begin('local-experience','Task-local conditional experience');s.rect('local-panel',1192,210,328,404,'#f0f8ee','#789e74',14);s.text('local-title',1212,251,['Task-local','experience'],28,'#3d693b',600)
 for i,(field,detail) in enumerate([('condition','when the lesson applies'),('lesson','supported adjustment'),('avoid_when','exceptions / mismatch'),('source_steps','executed interaction IDs')]):
  y=342+i*60;s.text('local-key-'+str(i),1212,y,field,23,'#355c35',600);s.text('local-detail-'+str(i),1212,y+27,detail,18)
 s.text('reset-note',1212,594,'Reset at each task boundary',18,'#3d693b');s.end()
 s.text('trace-artifact',72,878,['Completed','training traces'],20)
 s.module('graph-proposer',336,852,320,96,'Graph proposal','Roles · conditions · information flow','#ffffff','#aa805b',24,18)
 s.module('real-fragment-validator',744,844,456,116,'Real-fragment verification','Same frozen prefix: parent vs candidate\nNext action only · no GUI rollout','#ffffff','#aa805b',24,18)
 s.begin('approved-workflow','Approved versioned graph');s.rect('approved-version-box',1280,852,256,96,'#ffffff','#aa805b');s.text('approved-label',1296,882,'Approved workflow',23,weight=600);s.graph('approved-small-graph',1320,922,True);s.end()
 s.text('legend',50,1003,'Solid: task interaction    Dashed: next-task workflow update    Roles are configurable; validation checks local executability',19)
 s.save(BASE/'02-figure-studio/YZ-Figure-Studio-editable.svg')

def diagram_design():
 paper='#f5f5f5';ink='#2d3142';muted='#4f5d75';accent='#bf4520'
 s=SVG('yz-diagram-design',1280,880,'YZ: Experience-guided semantic exploration',paper,'Geist, Arial, sans-serif')
 s.parts[0]=s.parts[0].replace('<svg ','<svg id="yz-diagram-design-root" ',1)
 s.text('execution-eyebrow',40,44,'YZ / WITHIN-TASK ADAPTATION',16,muted,600)
 s.rect('runtime-boundary',24,68,1232,512,'#f0f0f1','#bfc0c0',8)
 s.rect('workflow-boundary',24,628,1232,192,'#f0f0f1','#bfc0c0',8)
 s.text('workflow-eyebrow',40,616,'BETWEEN-TASK WORKFLOW UPDATE',16,muted,600)
 # Orthogonal routing. Labels are separate from the stroke by 8px or more.
 s.path('input-edge','M232,256 H336',muted,1.8);s.label('input-edge-label',284,240,'GOAL + VIEW',16,paper,muted)
 s.path('action-edge','M776,256 H984',muted,1.8);s.label('action-edge-label',880,240,'ONE ACTION',16,paper,muted)
 s.path('observation-loop','M1208,256 H1240 V92 H140 V192',muted,1.8);s.label('observation-label',1032,84,'NEXT VIEW',16,paper,muted)
 s.path('feedback-edge','M1096,320 V412',muted,1.8);s.label('feedback-edge-label',1168,370,'FEEDBACK',16,paper,muted)
 s.path('revision-edge','M936,460 H844 V348 H776',muted,1.8);s.label('revision-label',864,444,'REVISE',16,paper,muted)
 s.path('experience-edge','M1016,516 V556 H704 V472 H656',muted,1.8);s.label('experience-label',856,548,'EXECUTED STEPS',16,paper,muted)
 s.path('local-reuse-edge','M504,412 V364',muted,1.8);s.label('local-reuse-label',596,394,'LOCAL LESSONS',16,paper,muted)
 s.path('training-trace-edge','M1168,516 V684',muted,1.8,True);s.label('training-trace-label',1156,612,'TRAIN TRACES',16,paper,muted)
 s.path('candidate-edge','M920,736 H816',muted,1.8,True);s.label('candidate-edge-label',868,720,'PROPOSAL',16,paper,muted)
 s.path('accepted-edge','M456,736 H352',muted,1.8,True);s.label('accepted-edge-label',404,720,'ACCEPT',16,paper,muted)
 s.path('graph-update-edge','M208,684 V600 H288 V348 H336',muted,1.8,True);s.label('graph-update-label',358,590,'NEXT TASK',16,paper,muted)
 s.module('input',48,192,184,128,'Task + screen','Goal g\nScreenshot o_t',paper,ink,21,19)
 s.module('explorer',336,168,440,196,'Semantic exploration','Facts / unknowns\nRoute hypotheses\nProgress / abandon conditions', '#fbf0eb',accent,26,22)
 s.module('execution',984,192,224,128,'GUI execution','Click / type / key\nVisible GUI only',paper,ink,23,18)
 s.module('monitor',936,412,272,104,'Progress monitor','progress / stalled\nor uncertain',paper,ink,23,17)
 s.module('memory',352,412,304,104,'Task-local experience','Conditions + source steps\nReset each task','#fbf0eb',accent,23,18)
 s.module('proposer',920,684,288,112,'Propose role graph','Topology / gates',paper,ink,23,18)
 s.module('validator',456,684,360,112,'Real-fragment check','Same prefix, two workflows\nNext action; no GUI rollout',paper,ink,23,18)
 s.begin('approved-workflow','Approved versioned workflow');s.rect('approved-node',64,684,288,112,paper,ink,6);s.text('approved-title',84,720,'Approved workflow',23,ink,600);s.graph('approved-graph',108,766,True);s.end()
 s.path('legend-solid','M40,848 H88',muted,1.8);s.text('legend-solid-text',104,854,'Within-task interaction',17,muted)
 s.path('legend-dashed','M504,848 H552',muted,1.8,True);s.text('legend-dashed-text',568,854,'Next-task workflow adaptation',17,muted)
 svg=s.finish()
 css='''body{margin:0;background:#f5f5f5;color:#2d3142;font-family:Geist,Arial,sans-serif}main{padding:32px;max-width:1380px;margin:auto;min-width:0}h1{font-family:"Instrument Serif",Georgia,serif;font-size:42px;font-weight:400;margin:0 0 8px}p{color:#4f5d75;font-size:17px;margin:0 0 24px}.diagram-container{width:100%;overflow-x:auto}svg{display:block;width:100%;min-width:1280px}svg .edge-label{font-family:"Geist Mono",monospace}@media print{.diagram-container{overflow-x:visible}svg{min-width:0}}'''
 document='<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>YZ framework — Diagram Design</title><link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&amp;family=Geist+Mono:wght@400;500;600&amp;family=Instrument+Serif&amp;display=swap" rel="stylesheet"><style>'+css+'</style></head><body><main><h1>YZ: Experience-guided semantic exploration</h1><p>Semantic routes within tasks. Evidence-driven workflows between tasks.</p><div class="diagram-container">'+svg+'</div></main></body></html>'
 (BASE/'05-diagram-design/YZ-Diagram-Design.html').write_text(document,encoding='utf-8')

if __name__=='__main__':paperbanana();studio();diagram_design()
