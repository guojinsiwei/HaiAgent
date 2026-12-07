from common import *
import re,xml.etree.ElementTree as ET,urllib.parse

f=Fig();dark='#292E36';blue='#4B718A';red='#B46B5D';green='#38836F';gold='#A57C37';purple='#78668F'
f.text(125,40,1540,58,'Evidence changes the route. Traces change the workflow.',38,dark,True,serif=True)
f.text(125,111,1400,42,'01   WITHIN A TASK',25,blue,True)
f.line([(125,161),(1675,161)],'#D6DDE0',1.3,False)
f.text(140,187,1340,42,'Task: find the email of the author of a target review',30,dark)

# The branch geometry tells the mechanism through one concrete task.
f.text(140,270,390,40,'Unresolved identity',28,dark,True)
f.customers(140,331,310,170)
f.text(140,521,390,72,'Two matching names.\nThe author is still unknown.',25,MUTED)
f.line([(450,391),(560,391),(560,315),(690,315)],blue,2.4)
f.text(488,276,180,36,'Propose H₀',24,blue)

f.rect(690,265,310,100,'#FBF4F0','none',4)
f.text(712,272,270,40,'H₀  Customer profile',26,red,True)
f.text(712,318,270,35,'Expect author → email',24,dark)
f.line([(1000,315),(1120,315)],red,2.4)
f.text(1015,270,110,34,'click',24,red,align='center')
f.rect(1120,257,440,111,'white','#DBCBC5',3,1.5)
f.text(1182,268,355,38,'Inline editor opens',27,red,True)
f.text(1182,313,355,38,'Expected author link is absent',24,dark)
# Reject the specific hypothesis, then take a supported route.
f.line([(1340,368),(1340,424),(845,424),(845,480)],red,2.4)
f.rect(997,405,265,36,'white','none',0)
f.text(1004,403,251,40,'Evidence → reconsider',24,red,align='center')
f.rect(690,480,310,100,'#EDF5F1','none',4)
f.text(712,488,270,40,'H₁  Review detail',27,green,True)
f.text(712,531,270,35,'Inspect author relation',24,dark)
f.line([(1000,530),(1120,530)],green,2.4)
f.text(1010,483,110,34,'inspect',24,green,align='center')
f.rect(1120,475,440,115,'white','#BED6CC',3,1.5)
f.text(1182,489,355,38,'Author evidence found',27,green,True)
f.text(1182,534,355,38,'Review → author → email',25,dark)

f.line([(140,632),(1560,632)],'#DED9CD',1.4,False)
f.text(190,649,330,36,'Task-local lesson',25,gold,True)
f.text(525,649,1040,36,'Inline-edit fields do not establish authorship; inspect the review detail.',25,dark)

# A different time scale reads right-to-left and closes at the next task.
f.text(125,738,1250,42,'02   BETWEEN TRAINING TASKS',25,purple,True)
f.line([(1560,555),(1640,555),(1640,850),(1560,850)],purple,2.4,dash=True)
f.rect(1575,657,170,70,'white','none',0)
f.text(1575,657,170,70,'After task\ncompletion',24,purple,align='center')

for x,title in [(1300,'Collect traces'),(935,'Propose a graph'),(545,'Check a fragment'),(155,'Select & bind')]:
    f.text(x,826,340,40,title,28,dark,True)
f.text(1300,886,300,108,'Actions\nObservations\nExecuted source steps',25,MUTED)
f.text(935,878,300,35,'Parent → candidate',25,purple)
# Tiny illustrative graph edit: clear change without a second system overview.
for cx,cy in [(965,960),(1035,925),(1105,960),(1035,995)]:f.ellipse(cx-11,cy-11,22,22,'white',purple,2)
for pts in [[(976,955),(1024,930)],[(1046,930),(1094,955)],[(976,965),(1024,990)],[(1046,990),(1094,965)]]:f.line(pts,purple,1.8,False)
f.line([(1035,936),(1035,984)],gold,2)
f.text(1130,940,150,70,'Edit roles,\nedges, gates',24,MUTED)
f.text(545,880,330,36,'Same frozen real input',24,MUTED)
f.rect(545,930,141,45,PB,'none',3);f.text(550,934,131,35,'Parent',24,blue,True,'center')
f.rect(704,930,156,45,PP,'none',3);f.text(709,934,146,35,'Candidate',24,purple,True,'center')
f.text(545,991,330,35,'Next action · zero GUI',24,MUTED)
f.text(155,884,320,77,'Adopt candidate\nor retain parent',26,dark)
f.text(155,980,330,40,'Use at the next task',25,gold,True)
for x1,x2 in [(1280,1250),(915,875),(525,490)]:f.line([(x1,850),(x2,850)],purple,2.8)
f.line([(300,1035),(80,1035),(80,209),(125,209)],gold,2.4,dash=True)
f.text(125,1080,1535,36,'Graph fixed within a task  ·  Task-local experience resets each task  ·  Base model weights remain fixed',24,MUTED,align='center')
dest=f.save('10-evidence-story','证据驱动的路线修正与反向进化回路',1800,1150)

# Reuse licensed icon assets; vectors remain native in SVG and replaceable in Draw.io.
svg=(dest/'Figure3.svg').read_text(encoding='utf-8');tree=ET.parse(dest/'Figure3.drawio');rt=tree.getroot().find('.//root')
for o in f.items:
    if o['kind']!='text':continue
    font='Georgia' if o['serif'] else 'Calibri'
    svg=re.sub(r'(<text id="'+o['id']+r'"[^>]*font-family=")[^"]+',lambda m:m[1]+font,svg)
    cell=rt.find("mxCell[@id='"+o['id']+"']");cell.set('style',re.sub(r'fontFamily=[^;]+','fontFamily='+font,cell.get('style')))
icons=[('mouse-pointer-click',1138,277,33,red),('circle-check',1138,497,33,green),('notebook-pen',142,649,34,gold),('files',1300,787,30,purple),('network',935,787,30,purple),('git-compare-arrows',545,787,30,purple),('repeat-2',155,787,30,gold)]
extra=[]
for i,(name,x,y,size,color) in enumerate(icons):
    icon=ET.fromstring((ROOT/'icon-assets'/('lucide-'+name+'.svg')).read_text(encoding='utf-8'))
    icon.set('width',str(size));icon.set('height',str(size));icon.set('stroke-width','1.6')
    raw=ET.tostring(icon,encoding='unicode').replace('ns0:','').replace(':ns0','').replace('currentColor',color)
    extra.append(raw.replace('<svg ',f'<svg x="{x}" y="{y}" ',1))
    c=ET.SubElement(rt,'mxCell',id='icon'+str(i),vertex='1',parent='1',style='shape=image;aspect=fixed;image=data:image/svg+xml,'+urllib.parse.quote(raw,safe='')+';')
    ET.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(size),height=str(size),attrib={'as':'geometry'})
svg=svg.replace('</svg>','\n'.join(extra)+'\n</svg>');(dest/'Figure3.svg').write_text(svg,encoding='utf-8');tree.write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
(dest/'design-notes.txt').write_text('New topology, derived from the established review-author example in 02-central-orbit. Top: observed evidence rejects H0 and motivates H1. Bottom: completed training traces flow right-to-left through graph proposal, paired local check and selection; selected graph is bound at next task. Small graph is schematic, not a measured learned graph. Lucide SVG icons retain original license in ../../icon-assets. No stacked pages or funnel composition. Draft caption: Evidence-guided route revision within a task and trace-guided workflow evolution between training tasks. Figures and labels are schematic.',encoding='utf-8')

