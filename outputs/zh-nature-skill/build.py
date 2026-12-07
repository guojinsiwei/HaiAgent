from pathlib import Path
from html import escape
import json
from PIL import ImageFont

B=Path(__file__).resolve().parent
W,H=518,340
INK='#182D35'; LINE='#7C8D94'; PALE='#F4F7F7'; TEAL='#2F847D'; TINT='#E4F1EE'
parts=[]; labels=[]
def add(s): parts.append(s)
def group(i): add(f'<g id="{i}">')
def end(): add('</g>')
def rect(x,y,w,h,fill='white',stroke=LINE,r=4):
 add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="0.65"/>')
def txt(x,y,s,size=6.7,bold=False,anchor='middle'):
 font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf' if bold else 'C:/Windows/Fonts/arial.ttf',round(size*100))
 width=font.getlength(s)/100
 labels.append(dict(text=s,x=x,y=y,size=size,width=width))
 add(f'<text x="{x}" y="{y}" font-family="Arial" font-size="{size}" font-weight="{700 if bold else 400}" fill="{INK}" text-anchor="{anchor}">{escape(s)}</text>')
def path(d,color=INK,arrow=True,dash=False,width=.85):
 add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"'+(' stroke-dasharray="3 2"' if dash else '')+(f' marker-end="url(#arrow-{("teal" if color==TEAL else "ink")})"' if arrow else '')+'/>')
def line(x,y,X,Y,**kw):path(f'M{x},{y} L{X},{Y}',**kw)
def node(x,y,w,title,body):
 group('n:'+title.lower());rect(x,y,w,31,PALE);txt(x+w/2,y+12,title,6.7);txt(x+w/2,y+23,body,6);end()
def mini_node(x,y,label,w=24):
 rect(x,y,w,13,'white',TEAL,2);txt(x+w/2,y+9,label,6)

add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" viewBox="0 0 {W} {H}">')
add('<title>ZH: task-local reasoning and workflow evolution without cross-task task memory</title>')
add('<desc>Editable method schematic. Role topology is illustrative. Initial Graph contains one Solver. A paired real-fragment screen permits provisional use on subsequent tasks and does not prove task-level gains.</desc>')
add('<defs>')
for k,c in [('ink',INK),('teal',TEAL)]:
 add(f'<marker id="arrow-{k}" markerWidth="5" markerHeight="5" refX="4.5" refY="2.5" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L5,2.5 L0,5 Z" fill="{c}"/></marker>')
add('</defs>')
rect(0,0,W,H,'white','none',0)
txt(12,15,'a   Within-task execution',7,True,'start')
txt(506,15,'ZH · task-experience memory disabled',6.7,False,'end')
group('c:execution');rect(12,26,494,145,'white','#A8B6BA',6)
group('n:environment');rect(24,62,70,66,'white');txt(59,75,'Environment')
rect(42,83,34,22,'white',LINE,1);line(42,88,76,88,arrow=False,width=.5)
rect(46,92,10,9,PALE,LINE,0);line(60,93,72,93,arrow=False,width=.5);line(60,97,70,97,arrow=False,width=.5)
line(56,108,62,108,arrow=False,width=.7);txt(59,119,'Visible GUI only',6);end()
group('n:workflow');rect(132,42,244,102,'white',LINE,5)
txt(254,54,'Version-bound workflow Graph',7,True)
txt(254,65,'Illustrative evolved topology · conditions select role calls',6)
roles=[('Converter','Perceive'),('Monitor','Check'),('Planner','Plan'),('Remember','Extract'),('Solver','Act')]
for j,(title,body) in enumerate(roles):
 x=140+46*j;node(x,80,40,title,body)
 if j<4:line(x+40,95.5,x+46,95.5,width=.7)
txt(254,126,'Only the final Solver action reaches the GUI',6.7)
txt(254,137,'Graph stays fixed throughout the current task',6)
end()
group('n:local-memory');rect(413,62,79,66,PALE)
txt(452.5,75,'Task-local memory');txt(452.5,92,'Conditional lessons',6)
txt(452.5,103,'from executed steps',6);txt(452.5,119,'Reset for each task',6);end()
group('e:observation');line(94,84,132,84,width=1.1);txt(113,77,'1  Observe',6);end()
group('e:memory-write');line(376,85,413,85,width=.7);txt(394.5,78,'Write',6);end()
group('e:memory-read');line(413,108,376,108,width=.7);txt(394.5,101,'Retrieve',6);end()
group('e:gui-feedback');path('M254,144 L254,156 L59,156 L59,128',width=1.1)
txt(158,152,'2  Execute action; observe the next screen',6);end()
end()

txt(12,188,'b   Between-task workflow evolution',7,True,'start')
txt(506,188,'Training trajectories only',6.7,False,'end')
group('c:evolution');rect(12,199,494,119,'white','#A8B6BA',6)
group('n:trajectory');rect(24,219,112,61,PALE)
txt(80,231,'Training evidence',7,True)
rect(34,243,14,20,'white',LINE,1);rect(31,246,14,20,'white',LINE,1)
for yy in [251,255,259]:line(34,yy,42,yy,arrow=False,width=.5)
txt(91,247,'Source-checked',6);txt(91,257,'interaction traces',6)
txt(80,274,'3  Every 4 valid trajectories',6);end()
group('n:workflow-learning');rect(174,219,135,61,TINT,TEAL)
txt(241.5,231,'Workflow learning',7,True)
mini_node(184,240,'Solver',29);line(216,246.5,229,246.5,color=TEAL)
mini_node(234,240,'C',16);line(250,246.5,258,246.5,color=TEAL);mini_node(258,240,'S',16)
txt(287,249,'…',6)
txt(241.5,265,'Complete candidate Graph',6.7)
txt(241.5,274,'and collaboration lessons',6);end()
group('n:fragment-screen');rect(347,219,145,61,'white')
txt(419.5,231,'Paired real-fragment trial',7,True)
rect(359,239,51,15,PALE,LINE,2);txt(384.5,249,'Parent',6)
rect(429,239,51,15,TINT,TEAL,2);txt(454.5,249,'Candidate',6)
txt(419.5,264,'Same input · real model · zero GUI',6)
txt(419.5,274,'Stop at the next proposed action',6);end()
group('e:learn');line(136,248,174,248);txt(155,241,'Propose',6);end()
group('e:validate');line(309,248,347,248);txt(328,241,'4  Validate',6);end()
group('n:release');rect(347,293,145,17,TINT,TEAL,3)
txt(419.5,304,'5  Provisional version for later tasks',6)
line(419.5,280,419.5,293,color=TEAL);end()
txt(24,297,'Initial Graph: one Solver; empty experience stores.',6,False,'start')
txt(24,308,'Rejected candidates retain the active version.',6,False,'start')
end()
group('e:publish-feedback')
path('M492,301 Q512,301 512,281 L512,44 Q512,34 502,34 L254,34 L254,42',color=TEAL,dash=True,width=.85)
end()
txt(12,333,'Solid: execution / learning flow. Dashed: published-version feedback. Local trial acceptance does not establish task-level gain.',6,False,'start')
add('</svg>')
(B/'ZH-nature.svg').write_text('\n'.join(parts),encoding='utf-8')
(B/'text-layout.json').write_text(json.dumps(labels,indent=2),encoding='utf-8')
print('Wrote editable SVG')
