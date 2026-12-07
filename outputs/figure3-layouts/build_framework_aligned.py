from pathlib import Path
refined=Path(__file__).with_name('build_paper_refined.py').read_text(encoding='utf-8')
exec(refined.split('\nlayout=')[0],globals())
K='#193745'; B='#38667F'; LB='#E1EFF5'; C='#C2DFEC'; G='#287E78'; R='#B65B50'; Y='#F8EBCD'

class Aligned(Refined):
 def __init__(self):super().__init__();self.fonts={}
 def text(self,x,y,w,h,s,size=28,color=K,bold=False,align='left',serif=True):
  labels={'Local\nlesson':'Task-local\nmemory','Completed traces':'Training traces','Paired local check':'Paired local verification'}
  s=labels.get(s,s)
  if s=='action':
   self.line([(x+35,y+3),(x+64,y+28),(x+50,y+29),(x+57,y+42),(x+49,y+46),(x+42,y+32),(x+34,y+41),(x+35,y+3)],K,2,False)
   return
  title=s.startswith('Within a task:') or s.startswith('Between tasks:')
  formula=s in ['G','G′']
  font='Comic Sans MS' if title else 'Times New Roman' if formula else 'Arial'
  bold=title or s in ['Semantic\nstate','Task-local\nmemory','Training traces','Propose G′','Paired local verification','Adopt / retain','Next task','Inline edit','Author → email']
  if title:size=35 if s.startswith('Within') else 33
  elif s=='Paired local verification':size=29
  elif bold:size=min(size,29)
  elif s.startswith('Same input'):size=22
  else:size=min(size,27)
  filename='comicbd.ttf' if title else 'timesbd.ttf' if formula and bold else 'times.ttf' if formula else 'arialbd.ttf' if bold else 'arial.ttf'
  while size>18 and max(ImageFont.truetype('C:/Windows/Fonts/'+filename,size).getlength(a) for a in s.split('\n'))>w-3:size-=1
  ident=Fig.text(self,x,y,w,h,s,size,color,bold,align,False)
  self.fonts[ident]=(font,filename)
  return ident
 def box(self,x,y,w,h,col='#777777'):
  fill='none'
  if x==470:fill='#FCF2EF'
  elif x==830:fill='#F1F8F4'
  elif x==1267 and y==106:fill='#FCF9F0'
  self.rect(x,y,w,h,fill,'#7896A3',18,1.6,dash=True)
 def arrow(self,pts):self.line(pts,G,7,True)
 def stack(self,x,y,w,h,fill=LB):
  for d in [14,7,0]:self.rect(x+d,y-d,w,h,'#F1F6F7' if d else LB,B,8,1.7)
 def note(self,x,y,w=105,h=125):
  self.rect(x+7,y-6,w,h,'#F8EBCD',B,6,1.7)
  self.rect(x,y,w,h,'#E4F1EB',G,6,1.8)
  for j in range(3):self.line([(x+16,y+36+j*23),(x+w-17-j*5,y+36+j*23)],G,2,False)
 def robot(self,x,y,s=1,glass=False):
  if glass:
   super().robot(x,y,s,True)
   self.ellipse(x+130*s,y-7*s,25*s,25*s,'white',B,2.2)
   self.line([(x+152*s,y+15*s),(x+164*s,y+27*s)],B,3,False)
  else:
   self.line([(x+58,y+51),(x+104,y+6)],B,8,False)
   self.line([(x+58,y+51),(x+104,y+6)],'#F8EBCD',4,False)
   self.line([(x+51,y+59),(x+56,y+45),(x+65,y+54),(x+51,y+59)],K,1.5,False)
   self.line([(x+101,y+3),(x+108,y+10)],R,4,False)
 def browser(self,x,y,w,h,kind='names',stack=True):
  super().browser(x,y,w,h,kind,stack)
  # Keep the reference's browser cue with restrained pastel control dots.
  for j,col in enumerate(['#E4AAA0','#E8D394','#A9CDBF']):self.ellipse(x+13+j*15,y+10,7,7,col,'none')

layout='\nf=Aligned()'+source.split('\nf=Paper()')[1].split('\ndest=f.save')[0]
layout=layout.replace('[(1198,540),(1210,540),(1210,319),(1200,319)]','[(1198,540),(1215,540),(1215,132),(1140,132),(1140,153)]')
exec(layout,globals())
mapping={'#242424':K,'#151515':K,'#446E9D':B,'#4275CA':B,'#EEF3F8':LB,'#DDEBFA':LB,'#D2E2EE':C,'#587C56':G,'#638D33':G,'#AB514A':R,'#E54136':R,'#91C75F':'#BFDCCB','#D5E2D2':'#C5DFD2','#555555':'#7896A3','#777777':'#91A8B1','#949494':'#91A8B1','#727272':'#7F9BA8','#999999':'#91A8B1','#F2F4F6':'#F8EBCD','#F3F3F3':'#EDF3F5'}
for o in f.items:
 for field in ['color','fill','stroke']:
  if field in o:o[field]=mapping.get(o[field],o[field])
 if o['kind']=='rect' and o['group'] in ['Propose graph','Adopt or retain'] and o['fill']=='white' and o['w']<170:o['fill']='#E4F1EB'
dest=f.save('17-framework-aligned','与SAGE框架图对齐的机制图',W,H)
svg=(dest/'Figure3.svg').read_text(encoding='utf-8')
tree=ET.parse(dest/'Figure3.drawio');rt=tree.getroot().find('.//root');issues=[]
for o in f.items:
 if o['kind']!='text':continue
 family,filename=f.fonts[o['id']]
 svg=re.sub(r'(<text id="'+o['id']+r'"[^>]*font-family=")[^"]+',lambda m:m[1]+family,svg)
 cell=rt.find("mxCell[@id='"+o['id']+"']")
 cell.set('style',re.sub(r'fontFamily=[^;]+','fontFamily='+family,cell.get('style')))
 ft=ImageFont.truetype('C:/Windows/Fonts/'+filename,o['size'])
 if any(ft.getlength(line)>o['w'] for line in o['s'].split('\n')):issues.append(o['s'])
svg=svg.replace('markerWidth="12" markerHeight="12" refX="11" refY="5"','markerWidth="18" markerHeight="20" refX="17" refY="10"').replace('M0,0 L11,5 L0,10 Z','M0,0 L17,10 L0,20 Z')
(dest/'Figure3.svg').write_text(svg,encoding='utf-8')
for cell in rt.findall('mxCell'):
 if 'style' in cell.attrib:cell.set('style',cell.get('style').replace('endSize=9','endSize=6'))
tree.write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
(dest/'text-fit.json').write_text(json.dumps(issues,ensure_ascii=False),encoding='utf-8')
(dest/'design-notes.txt').write_text('Style harmonization with user-supplied SAGE framework. Retains mechanism-card layout while aligning dark blue-gray ink, pale blue/mint/coral/cream fills, teal arrows and rounded handwritten headings. Native source uses Comic Sans MS headings, Arial labels, Times New Roman formulas. All text and graphics editable; schematic GUI and graph examples only. Terminology aligned to task-local memory, training traces, paired local verification. Fixed within-task graph and model weights; zero GUI rollout paired next-action check. Illustrated preview is a separate imagegen edit, not a pixel-identical export of this native reconstruction. No actual workflow superiority or score is implied.',encoding='utf-8')
print('Font fit:',issues)
