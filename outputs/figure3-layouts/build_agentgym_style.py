from build_graphic_layouts import Graphic, ROOT
import math, re, json, xml.etree.ElementTree as ET, zlib, base64, urllib.parse
from PIL import ImageFont

INK='#18202B'; BLUE='#315F9B'; GREEN='#689A51'; RED='#BB6557'; GOLD='#BF8538'
class Gym(Graphic):
 def text(self,x,y,w,h,s,size=28,color=INK,bold=False,align='left',serif=True):
  return super().text(x,y,w,h,s,size,color,bold,align,serif)
 def card2(self,x,y,w,h,title,fill='#E7F0FF',stroke=BLUE):
  self.rect(x+5,y+7,w,h,'#E9EDF1','none',20)
  self.rect(x,y,w,h,'white',stroke,18,2.5)
  self.rect(x+2,y+2,w-4,52,fill,'none',16)
  self.line([(x,y+54),(x+w,y+54)],stroke,1.8,False)
  self.text(x+12,y+5,w-24,44,title,28,INK,True,'center')
 def arc(self,cx,cy,r,a,b):
  self.line([(cx+r*math.cos(math.radians(a+(b-a)*i/45)),cy+r*math.sin(math.radians(a+(b-a)*i/45))) for i in range(46)],GREEN,2.8,True,True)

f=Gym();W=2200;H=1060
f.rect(14,14,W-28,H-28,'none',INK,24,2.4)
f.text(390,37,740,67,'SAGE',55,INK,True,'center')
f.text(400,108,710,42,'Workflow self-evolution',31,INK,True,'center')
f.text(1190,52,940,61,'Semantic exploration',43,INK,True,'center')
f.text(1210,115,900,39,'Observe  ·  hypothesize  ·  verify  ·  revise',27,BLUE,False,'center')

# Side cards provide task input and local experience.
f.card2(42,194,290,270,'Task query')
f.ico('files',60,269,50,BLUE)
f.text(125,260,193,108,'Find the review\nauthor’s email',24,BLUE,True)
f.rect(82,381,130,62,'#F4F8FC',BLUE,7,1.8)
for j in range(3):f.line([(96,396+j*15),(185-j*11,396+j*15)],BLUE,2,False)
f.ico('scan-eye',249,394,42,BLUE)
f.card2(42,676,290,275,'Local experience','#FFE8CE',GOLD)
f.ico('notebook-pen',66,756,68,GOLD)
f.text(151,755,165,90,'Condition\n+ lesson',27,INK,True)
f.line([(72,867),(129,867)],GOLD,3,False)
f.text(143,844,172,49,'Evidence',26,GOLD)
f.text(59,910,255,32,'Reset each task',23,GOLD,False,'center')
f.ico('route',117,515,70,INK)
f.text(50,588,276,45,'Task-local state',28,INK,True,'center')

# Four quadrants contain compact graphical operations.
cx,cy,rr=755,560,350
f.arc(cx,cy,374,-142,-42);f.arc(cx,cy,374,-36,41)
f.arc(cx,cy,374,48,137);f.arc(cx,cy,374,144,218)
f.text(474,295,254,69,'1. Collect\ncompleted traces',28,INK,True,'center')
f.traces(476,392,230)
f.text(462,490,210,48,'Observation · action\nfeedback',20,INK,False,'center')
f.text(793,295,254,69,'2. Propose\na workflow edit',28,INK,True,'center')
f.net(836,412,139,90,True,BLUE)
f.text(846,517,228,38,'Parent G → candidate G′',21,BLUE,False,'center')
f.text(802,634,252,69,'3. Check the\nnext action',28,INK,True,'center')
f.text(805,702,265,31,'Same input · zero GUI',22,BLUE,False,'center')
f.rect(891,740,72,35,'white',BLUE,6,1.8)
f.ico('scan-eye',912,743,29,BLUE)
for x,label,col in [(838,'G',BLUE),(940,'G′',GREEN)]:
 f.line([(927,775),(927,788),(x+22,788),(x+22,801)],BLUE,2.2)
 f.rect(x,801,44,42,'white',col,7,2);f.text(x,802,44,38,label,27,col,True,'center')
f.text(467,634,260,69,'4. Adopt\nor retain',28,INK,True,'center')
f.net(550,754,100,70,False,BLUE)
f.tick(665,777,GREEN);f.ico('repeat-2',643,824,43,GOLD)
f.text(465,704,270,36,'Apply at the next task',22,INK,False,'center')
# Friendly vector robot in the central hub, matching the reference icon emphasis.
f.ellipse(cx-78,cy-78,156,156,'white','#A7BCA5',2)
f.rect(cx-48,cy-34,96,73,'#D9E7F6',BLUE,20,3)
f.rect(cx-59,cy-15,11,37,'#EBD6A8',BLUE,5,2)
f.rect(cx+48,cy-15,11,37,'#EBD6A8',BLUE,5,2)
for x in [cx-23,cx+23]:f.ellipse(x-9,cy-9,18,18,BLUE,'none')
f.line([(cx-15,cy+23),(cx+15,cy+23)],BLUE,3,False)
f.line([(cx,cy-35),(cx,cy-56)],BLUE,3,False);f.ellipse(cx-7,cy-65,14,14,GOLD,BLUE,2)

# Exploration board: semantic hypotheses followed by concrete GUI evidence.
f.rect(1175,201,974,735,'#FCFDFE',INK,14,2)
f.text(1210,222,270,40,'Semantic state',29,INK,True,'center')
f.gui(1225,282,260,170,'names')
f.text(1215,465,280,37,'Author unresolved',25,BLUE,False,'center')
f.line([(1488,364),(1545,364),(1545,318),(1628,318)],BLUE,2.6)
f.line([(1545,364),(1545,428),(1800,428),(1800,318),(1858,318)],GREEN,2.6)
for x,lab,col in [(1645,'H₀',RED),(1890,'H₁',GREEN)]:
 f.ellipse(x-31,287,62,62,'white',col,2.4);f.text(x-31,294,62,47,lab,30,col,True,'center')
f.text(1560,233,180,37,'Profile route',25,RED,True,'center')
f.text(1798,233,190,37,'Review route',25,GREEN,True,'center')
f.ico('route',2001,365,58,GREEN)
f.line([(1645,349),(1645,539),(1380,539),(1380,582)],RED,2.7)
f.line([(1921,318),(2078,318),(2078,540),(1935,540),(1935,582)],GREEN,2.7)
f.gui(1225,586,310,190,'edit',RED);f.cross(1530,590)
f.text(1217,790,326,42,'Inline edit ≠ author',27,RED,True,'center')
f.gui(1770,586,310,190,'review',GREEN);f.tick(2076,590,GREEN)
f.text(1762,793,326,42,'Review → author',27,GREEN,True,'center')
f.line([(1537,680),(1757,680)],GREEN,3)
f.ico('repeat-2',1618,602,50,GREEN)
f.text(1546,712,215,70,'Evidence-guided\nrevision',24,GREEN,True,'center')
f.text(1790,854,283,40,'author@email',27,BLUE,False,'center')
f.ico('circle-check',1741,858,34,GREEN)
f.line([(1925,836),(1925,854)],GREEN,2.2)
f.line([(1215,873),(1148,873),(1148,975),(346,975),(346,817),(332,817)],GOLD,2.2,dash=True)
f.text(426,982,701,37,'Task-local lesson',24,GOLD,False,'center')
# Completed traces close the outer training loop; the active graph stays fixed inside a task.
f.line([(2149,895),(2171,895),(2171,1019),(377,1019),(377,309),(464,309)],GREEN,2.5,dash=True)
f.text(1261,983,776,35,'Completed training tasks → traces',26,GREEN,True,'center')
f.line([(332,254),(356,254),(356,171),(1342,171),(1342,201)],BLUE,2.2,dash=True)
f.text(1194,940,940,33,'Graph fixed within a task  ·  Base LLM weights fixed',23,BLUE,False,'center')

dest=f.finish('14-agentgym-wheel','AgentGym式四象限圆盘',W,H)
# Replace the generic footer with the minimal boundary note already drawn above.
svg=(dest/'Figure3.svg').read_text(encoding='utf-8');tree=ET.parse(dest/'Figure3.drawio');rt=tree.getroot().find('.//root')
last=f.items[-1]['id'];svg=re.sub(r'<text id="'+last+r'".*?</text>','',svg,flags=re.S)
c=rt.find("mxCell[@id='"+last+"']");rt.remove(c)
# Exact editable annular sectors: custom draw.io stencils and equivalent SVG polygons.
sectors=[]
for i,(a,b,fill) in enumerate([(-178,-92,'#D6EBCF'),(-88,-2,'#D0E8C9'),(2,88,'#DEEDD6'),(92,178,'#CBE4C1')]):
 pts=[(cx+rr*math.cos(math.radians(a+(b-a)*j/50)),cy+rr*math.sin(math.radians(a+(b-a)*j/50))) for j in range(51)]
 pts += [(cx+82*math.cos(math.radians(b-(b-a)*j/30)),cy+82*math.sin(math.radians(b-(b-a)*j/30))) for j in range(31)]
 sectors.append('<polygon points="'+' '.join(f'{x:.3f},{y:.3f}' for x,y in pts)+f'" fill="{fill}" stroke="#82A871" stroke-width="2.4"/>')
 local=[(x-(cx-rr),y-(cy-rr)) for x,y in pts]
 shape=ET.Element('shape',name='quadrant',w='700',h='700',aspect='fixed',strokewidth='inherit');ET.SubElement(shape,'connections');fg=ET.SubElement(shape,'foreground');path=ET.SubElement(fg,'path')
 for j,(x,y) in enumerate(local):ET.SubElement(path,'move' if j==0 else 'line',x=str(x),y=str(y))
 ET.SubElement(path,'close');ET.SubElement(fg,'fillstroke')
 co=zlib.compressobj(wbits=-15);packed=base64.b64encode(co.compress(ET.tostring(shape))+co.flush()).decode()
 raw='<svg xmlns="http://www.w3.org/2000/svg" width="700" height="700" viewBox="0 0 700 700"><polygon points="'+' '.join(f'{x:.3f},{y:.3f}' for x,y in local)+f'" fill="{fill}" stroke="#82A871" stroke-width="2.4"/></svg>'
 cell=ET.Element('mxCell',id='sector'+str(i),vertex='1',parent='1',style='shape=image;aspect=fixed;image=data:image/svg+xml,'+urllib.parse.quote(raw,safe='')+';')
 ET.SubElement(cell,'mxGeometry',x=str(cx-rr),y=str(cy-rr),width='700',height='700',attrib={'as':'geometry'});rt.insert(2+i,cell)
svg=svg.replace('</defs>','</defs>'+''.join(sectors))
# Times New Roman gives the academic serif character of the supplied reference.
svg=svg.replace('font-family="Georgia"','font-family="Times New Roman"')
for c in rt.findall('mxCell'):
 if 'style' in c.attrib:c.set('style',c.get('style').replace('fontFamily=Georgia','fontFamily=Times New Roman'))
(dest/'Figure3.svg').write_text(svg,encoding='utf-8');tree.write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
fits=[]
for o in f.items[:-1]:
 if o['kind']!='text':continue
 ft=ImageFont.truetype('C:/Windows/Fonts/'+('timesbd.ttf' if o['bold'] else 'times.ttf'),o['size'])
 for line in o['s'].split('\n'):
  if ft.getlength(line)>o['w']+1:fits.append({'text':line,'width':ft.getlength(line),'available':o['w']})
(dest/'text-fit.json').write_text(json.dumps(fits),encoding='utf-8')
(dest/'design-notes.txt').write_text('Style study using the supplied AgentGym figure: serif type, four pale-green quadrants, blue bordered cards, dashed outer loop, vector icons. Content from the established SAGE Figure 3 mechanism and review-author example; GUI screens and graph edit are schematic. No training performance bars are copied. Local paired check compares parent/candidate next-action executability on the same frozen input with zero GUI rollout; graph adoption occurs only between tasks. All labels/geometric elements editable in draw.io; quadrant shapes are vector stencils. Icons: Lucide ISC license in ../../icon-assets. Source size 2200x1060; small labels 21-23px are a style-preview adaptation, not a final venue-ready layout.\nCaption: Semantic evidence revises task routes while completed training traces drive workflow proposals, paired local checks, and adoption or retention for the next task. Model weights remain fixed.',encoding='utf-8')
print(dest)
