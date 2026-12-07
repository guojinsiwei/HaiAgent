from pathlib import Path
import json,math
ROOT=Path(__file__).resolve().parent
ns={'__file__':str(ROOT/'build_compact_case.py')}
exec((ROOT/'build_compact_case.py').read_text(encoding='utf8').split('\nf=Compact()')[0],ns)
Compact=ns['Compact'];INK=ns['INK'];BLUE=ns['BLUE'];GREEN=ns['GREEN'];PURPLE=ns['PURPLE']

class TwoColumn(Compact):
    def place_tree(self,top,stage,dx=0,initial=False):
        start=len(self.items);self.tree(top,stage)
        batch=self.items[start:]
        if initial:
            # Show the known customer candidates without yet emphasizing the editor loop.
            remove=set()
            for o in batch:
                if o['kind']=='line' and (o['pts'][0][0]>575 and o['pts'][0][1]<top+70):remove.add(o['id'])
                if o['kind']!='line':
                    if o.get('s')=='Inline edit':remove.add(o['id'])
                    if o['x']>=715 and o['y']<top+50:remove.add(o['id'])
            self.items[start:]=[o for o in batch if o['id'] not in remove]
            # IDs are based on item count in the engine; restore a unique sequence after pruning.
            for i,o in enumerate(self.items):o['id']='n'+str(i+2)
        for o in self.items[start:]:
            if o['kind']=='line':o['pts']=[(x+dx,y) for x,y in o['pts']]
            else:o['x']+=dx
    def band(self,x,y,w,s,fill):
        self.robot(x,y+5);self.rect(x+52,y,w-52,46,fill,'none',5)
        self.txt(x+67,y+5,w-82,36,s,22,False,INK)

f=TwoColumn();W=1800;H=1240
for dx,dy in [(0,0),(4,4),(8,8)]:f.rect(45+dx,25+dy,1645,78,'#E6F2D8','#4E7836',6,1.6)
f.txt(73,38,1585,60,'Find the email of the customer most unhappy with Olivia zip jacket.',31,True,INK)
f.ellipse(1710,42,49,49,BLUE,'none');f.ellipse(1727,51,15,15,'white','none');f.rect(1720,71,29,13,'white','none',6)
f.smalltext(45,118,1710,'WebArena Verified #244 · one archived task',INK,22,True)

f.txt(65,169,770,37,'(a) Locate the blocking unknown',29,True,INK)
f.txt(965,169,770,37,'(b) Revise with retained evidence',29,True,INK)
for x in [45,945]:f.rect(x,215,810,935,'white',INK,12,1.7,True)
for x in [65,965]:f.line([(x,700),(x+770,700)],'#D3D7D9',1.5,False,True)

# Left upper: candidate set from the original archived screenshot.
f.txt(65,239,770,34,'1   Two accounts share the name',25,True,INK)
f.place_tree(302,1,initial=True)
f.smalltext(80,494,215,'Candidate set · F13','#536A77',19,False,'left')
f.shot('F13',300,489,515,126,(170,561,343,86),False)
f.band(75,637,740,'Two emails; the author is still unknown.','#EFF7FB')

# Left lower: ineffective interaction loop, no fictitious baseline.
f.txt(65,723,770,34,'2   Detect the uninformative loop',25,True,INK)
f.place_tree(785,1)
f.band(75,987,740,'Monitor: name clicks only open an editor.','#EFF7FB')
f.smalltext(75,1038,740,'E13–E15 · repeated name-cell interaction','#536A77',19,False,'left')
f.rect(80,1080,735,48,'#F1F7EA',GREEN,6,1.5)
f.txt(95,1086,705,36,'Keep: review #351 + both Emma candidates',22,True,INK)

# Right upper: revision 2 proposal before E16–E18.
f.txt(965,239,770,34,'3   Propose a review-detail route',25,True,INK)
f.place_tree(302,2,900)
f.smalltext(980,493,730,'Retained facts from earlier observations','#536A77',19,False,'left')
for x,w,s in [(980,225,'Review #351'),(1220,225,'Nickname: Emma'),(1460,255,'Olivia jacket')]:
    f.rect(x,536,w,53,'#F1F7EA','none',6)
    f.txt(x+10,543,w-20,38,s,22,True,INK,'center')
f.band(975,637,740,'Planner: inspect attribution on review #351.','#F1F7EA')

# Right lower: observed navigation and evidence relations, then original pixels.
f.txt(965,723,770,34,'4   Resolve the author and email',25,True,INK)
f.place_tree(785,3,900)
f.smalltext(980,985,155,'F18 · evidence','#536A77',19,False,'left')
f.shot('F18',1123,978,592,73,(320,466,350,43),False)
f.check(988,1105)
f.rect(1015,1080,445,48,'#DDEECF','#527D37',6,1.5)
f.txt(1025,1086,425,36,'emma.lopez@gmail.com',25,True,'#315526','center')
f.rect(1480,1080,235,48,'#DDEECF','#527D37',6,1.5)
f.txt(1490,1086,215,36,'Official score: 1',22,True,'#315526','center')

# The cross-column handoff starts at the retained-evidence card and enters the proposal facts.
f.line([(815,1104),(900,1104),(900,562),(978,562)],GREEN,3.5,True)
f.txt(45,1175,1710,53,'Solid: observed route / evidence · Dashed Detail branch: proposed · Dashed loop: repeated interaction\nFaded: retained evidence · Gray: untried route · Both columns describe the same task.',20,False,'#60717A','center')

# The same blue / teal / coral palette as style 01.
def mix(c,t):return '#'+''.join(f'{round(int(c[i:i+2],16)*(1-t)+255*t):02X}' for i in (1,3,5))
c1,c2,c3='#3F7F9E','#368A7B','#B66A61'
mapping={'#172B37':'#243A44','#319ED1':c1,'#72B747':c2,'#B95FAE':c3,
 '#B7E5F5':mix(c1,.77),'#D9EDC7':mix(c2,.78),'#EFD1EA':mix(c3,.78),
 '#9FC1D0':mix(c1,.46),'#BAD3DE':mix(c1,.65),'#536A77':'#60747D','#60717A':'#60747D',
 '#E6F2D8':mix(c1,.93),'#4E7836':c1,'#F1F8FC':mix(c1,.94),'#EFF7FB':mix(c1,.94),
 '#F1F7EA':mix(c2,.94),'#F7EFF6':mix(c3,.94),'#DDEECF':mix(c3,.90),'#DEF0CB':mix(c3,.85),
 '#527D37':c3,'#315526':c3,'#C95143':'#AA524B','#FDE5DE':'#F9EDE8'}
for o in f.items:
    for k in ['color','fill','stroke']:
        if k in o:o[k]=mapping.get(o[k],o[k])
d=f.save_case('23-case-two-columns','两列真实案例 · 蓝绿珊瑚',W,H)
record=json.loads((d/'evidence.json').read_text(encoding='utf8'))
record['mechanism_scope']='Two columns describe one archived task, not a method comparison. Four panels: candidate set (F13), name-cell loop (E13–E15), D3 proposal after E15, and observed evidence after E16–E18. The cross-column arrow carries retained review evidence.'
(d/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
print(d)
