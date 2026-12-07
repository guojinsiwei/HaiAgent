from pathlib import Path
from PIL import Image
from collections import Counter
import json
p=Path(__file__).resolve().parent
selected=[1,3,4,8,10,11,13,17,21,28]
names=['Three-panel overview','Forward execution and backward adaptation','Central role graph with detail views','Two coupled loops','Execution and evolution bands','Four-stage architecture','Conditional route revision','Candidate workflow selection','Interaction timeline','Hierarchical abstraction']
data=[]
for i,n in zip(selected,names):
 im=Image.open(p/'references'/f'{i:02}.png').convert('RGB')
 colors=[('#%02x%02x%02x'%c,k) for c,k in Counter(im.getdata()).most_common(80) if max(c)-min(c)>12][:8]
 data.append(dict(template=i,design=n,sampled_colors=colors,typography='Reference font family inferred visually; redraw uses Georgia headings and Arial body.',layout='Adapt reference topology to SAGE, with explicit feedback and training boundary.',redraw=dict(canvas=[1600,900],title=32,panel=25,body=21,small=18,stroke=2,margin=40,gap=24,radius=16,icons='editable geometric GUI, evidence and role-graph primitives',arrow='solid for execution; dashed for training transfer')))
(p/'selection-and-style.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
(p/'diagram-brief.txt').write_text('SAGE framework alternatives\nContent authority: SAGE中文方法论初稿.docx and verified native Converter/Planner/Monitor/Solver/Critic roles.\nReferences: 30 embedded figures in supplied 论文绘图(2).docx; ordered IDs in references.json.\nSelected layouts: '+str(selected)+'\nUse reference composition and muted palette; original scientific labels and assets are not copied.\nAll ten show visual-to-semantic conversion, semantic routes, feedback and training-time role-graph adaptation with distinct compositions and focal details.\nTask-local experience remains; no cross-task task-experience bank. Foundation model fixed. Converter extracts evidence, not progress decisions. Monitor/Planner assess routes. Graph proposals pass local executability checks, not reward improvement verification. Testing uses frozen Graph.\nScreens in figures are labeled schematic. Candidate mini-graphs illustrate structure, not observed published versions.\nEditability: native SVG shapes/text and draw.io cells/connectors; no rasterized diagram inside sources.\nOnline embed preview unavailable in sandbox; primary paper-figures-tables SVG workflow provides rendered inspection. draw.io files receive XML validation and shared geometry export.\n',encoding='utf8')
print(data)
