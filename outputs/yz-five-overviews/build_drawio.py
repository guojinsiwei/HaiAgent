from pathlib import Path
import xml.etree.ElementTree as E
R=Path(__file__).resolve().parent/'03-drawio'
mx=E.Element('mxfile',host='app.diagrams.net',agent='drawio-diagram-builder',version='24.7.17');diagram=E.SubElement(mx,'diagram',id='YZ',name='YZ overview')
model=E.SubElement(diagram,'mxGraphModel',dx='1600',dy='960',grid='1',gridSize='8',guides='1',tooltips='1',connect='1',arrows='1',fold='1',page='1',pageScale='1',pageWidth='1600',pageHeight='960',math='0',shadow='0')
root=E.SubElement(model,'root');E.SubElement(root,'mxCell',id='0');E.SubElement(root,'mxCell',id='1',parent='0')
def node(id,x,y,w,h,text='',fill='#ffffff',stroke='#41586a',font=24,parent='1',extra=''):
 style=f'rounded=1;arcSize=10;whiteSpace=wrap;html=0;fillColor={fill};strokeColor={stroke};strokeWidth=2;fontFamily=Arial;fontSize={font};fontColor=#243746;spacing=14;'+extra
 cell=E.SubElement(root,'mxCell',id=id,value=text,style=style,vertex='1',parent=parent);E.SubElement(cell,'mxGeometry',x=str(x),y=str(y),width=str(w),height=str(h),attrib={'as':'geometry'});return cell
def text(id,x,y,w,h,value,size=24,parent='1',align='left',color='#243746',bold=False):
 return node(id,x,y,w,h,value,'none','none',size,parent,f'shape=text;align={align};verticalAlign=middle;spacing=0;fontColor={color};fontStyle={1 if bold else 0};')
def edge(id,source,target,points,label='',dash=False,parent='1',labelpos=None):
 style='edgeStyle=none;rounded=1;curved=0;html=0;strokeColor=#41586a;strokeWidth=2.2;endArrow=block;endFill=1;fontFamily=Arial;fontSize=19;fontColor=#41586a;labelBackgroundColor=#ffffff;'+('dashed=1;dashPattern=8 6;' if dash else '')
 cell=E.SubElement(root,'mxCell',id=id,value=label,style=style,edge='1',source=source,target=target,parent=parent)
 g=E.SubElement(cell,'mxGeometry',relative='1',attrib={'as':'geometry'})
 E.SubElement(g,'mxPoint',x=str(points[0][0]),y=str(points[0][1]),attrib={'as':'sourcePoint'});E.SubElement(g,'mxPoint',x=str(points[-1][0]),y=str(points[-1][1]),attrib={'as':'targetPoint'})
 if len(points)>2:
  a=E.SubElement(g,'Array',attrib={'as':'points'})
  for x,y in points[1:-1]:E.SubElement(a,'mxPoint',x=str(x),y=str(y))
 if labelpos:E.SubElement(g,'mxPoint',x=str(labelpos[0]),y=str(labelpos[1]),attrib={'as':'offset'})
 return cell
text('title',40,28,1500,56,'YZ: Semantic Exploration with Adaptive Workflows',38,bold=True)
node('runtime-zone',40,120,960,800,'','none','#7ca0bc',extra='dashed=1;')
node('workflow-zone',1060,120,500,800,'','none','#bd9167',extra='dashed=1;')
text('runtime-caption',64,144,830,40,'WITHIN-TASK INTERACTION',26,color='#315e7e',bold=True)
text('workflow-caption',1084,144,450,40,'WORKFLOW ADAPTATION',26,color='#815b38',bold=True)
node('observations',72,228,220,180,'Task goal\n+\ncurrent screenshot'.replace('\\n','\n'),'#f2f7fb','#7ca0bc',26)
node('explorer',392,220,520,270,'Semantic exploration','none','#7ca0bc',28,extra='verticalAlign=top;spacingTop=18;fontStyle=1;dashed=1;')
node('semantic-state',24,72,204,114,'Visible facts\n+ unknowns'.replace('\\n','\n'),'#ffffff','#b8cbd9',23,'explorer')
node('route-hypothesis',260,72,236,114,'Route hypothesis\nRevise / abandon'.replace('\\n','\n'),'#ffffff','#b8cbd9',23,'explorer')
edge('state-route','semantic-state','route-hypothesis',[(228,128),(260,128)],parent='explorer')
for id,x,label in [('solver',40,'Solver'),('planner',148,'Planner'),('monitor-role',256,'Monitor')]:node(id,x,212,88,44,label,'#ffffff','#7ca0bc',18,'explorer','shape=ellipse;spacing=0;')
edge('role-graph-a','solver','planner',[(128,234),(148,234)],parent='explorer');edge('role-graph-b','planner','monitor-role',[(236,234),(256,234)],dash=True,parent='explorer')
text('graph-note',370,208,142,52,'Configurable\nrole graph',17,'explorer')
node('gui-execution',72,594,220,144,'GUI execution\nOne visible action'.replace('\\n','\n'),'#f2f7fb','#7ca0bc',25)
node('feedback',392,594,240,144,'Progress monitor\nprogress / stalled\n/ uncertain'.replace('\\n','\n'),'#f2f7fb','#7ca0bc',23)
node('local-memory',704,594,264,144,'Task-local experience\ncondition / lesson\navoid_when\nsource_steps'.replace('\\n','\n'),'#edf7ed','#7fa17b',21)
text('reset-note',720,748,240,36,'Reset each task',21,color='#486e45')
node('proposal',1112,236,380,128,'Propose role graph\nTopology / gates / flow'.replace('\\n','\n'),'#fff6ed','#bd9167',26)
node('validator',1112,464,380,200,'Paired real-fragment check\n\nParent / candidate\nSame frozen real input\nNext action only\nNo GUI rollout'.replace('\\n','\n'),'#fff6ed','#bd9167',24)
node('approved',1112,768,380,112,'Approved workflow\nBind a version for the next task'.replace('\\n','\n'),'#fff6ed','#bd9167',25)
edge('goal-state','observations','explorer',[(292,318),(392,318)],'goal + view')
edge('next-action','explorer','gui-execution',[(648,490),(648,532),(180,532),(180,594)],'one action',labelpos=(-60,-18))
edge('next-view','gui-execution','observations',[(112,594),(112,408)],'next view',labelpos=(-60,0))
edge('receipt','gui-execution','feedback',[(292,666),(392,666)],'feedback')
edge('route-revision','feedback','explorer',[(512,594),(512,490)],'revise',labelpos=(-55,0))
edge('remember-local','feedback','local-memory',[(632,666),(704,666)],'extract')
edge('reuse-local','local-memory','explorer',[(824,594),(824,490)],'reuse',labelpos=(45,0))
edge('training-traces','feedback','proposal',[(512,738),(512,864),(1028,864),(1028,300),(1112,300)],'training traces',True)
edge('candidate-graph','proposal','validator',[(1304,364),(1304,464)],'candidate',True,labelpos=(65,0))
edge('approved-graph','validator','approved',[(1304,664),(1304,768)],'local trial',True,labelpos=(70,0))
edge('next-task-config','approved','explorer',[(1492,824),(1536,824),(1536,196),(944,196),(944,338),(912,338)],'next task',True)
text('legend',48,930,1500,28,'Solid: within-task interaction      Dashed: between-task workflow update      Model weights remain fixed',20)
# Flatten the coordinate hierarchy for interoperable SVG/XML editors, while
# retaining descriptive IDs. Every terminal uses explicit editable port anchors.
for cell in root.findall('mxCell'):
 if cell.get('parent')=='explorer':
  g=cell.find('mxGeometry');cell.set('parent','1')
  if cell.get('edge')=='1':
   for point in g.findall('.//mxPoint'):
    point.set('x',str(float(point.get('x','0'))+392));point.set('y',str(float(point.get('y','0'))+220))
  else:g.set('x',str(float(g.get('x','0'))+392));g.set('y',str(float(g.get('y','0'))+220))
cells={cell.get('id'):cell for cell in root.findall('mxCell')}
for cell in root.findall('mxCell'):
 if cell.get('edge')!='1':continue
 style=cell.get('style')
 for end,pointname,prefix in [('source','sourcePoint','exit'),('target','targetPoint','entry')]:
  box=cells[cell.get(end)].find('mxGeometry');pt=cell.find(f"mxGeometry/mxPoint[@as='{pointname}']")
  x=(float(pt.get('x'))-float(box.get('x')))/float(box.get('width'));y=(float(pt.get('y'))-float(box.get('y')))/float(box.get('height'))
  style+=f'{prefix}X={x};{prefix}Y={y};{prefix}Perimeter=0;'
 cell.set('style',style)
E.indent(mx);E.ElementTree(mx).write(R/'YZ-Drawio.drawio',encoding='utf-8',xml_declaration=True)
