from common import *
import re,xml.etree.ElementTree as ET,urllib.parse,zipfile
from PIL import ImageFont

DARK='#263849';B='#5489AB';G='#388B74';R='#C8796A';P='#8972AA';Y='#BB9348'
LB='#EAF3F8';LG='#E8F4EE';LR='#FBEDE7';LP='#F1ECF7';LY='#FCF4DF'

class Graphic(Fig):
    def __init__(self):super().__init__();self.icons=[]
    def ico(self,n,x,y,s=48,c=B):self.icons.append((n,x,y,s,c))
    def label2(self,x,y,w,s,c=DARK,size=27):self.text(x,y,w,42,s,size,c,True,'center')
    def tick(self,x,y,c=G):self.ellipse(x-19,y-19,38,38,'white',c,2);self.line([(x-9,y),(x-2,y+7),(x+11,y-9)],c,3,False)
    def cross(self,x,y):self.ellipse(x-19,y-19,38,38,'white',R,2);self.line([(x-7,y-7),(x+7,y+7)],R,3,False);self.line([(x+7,y-7),(x-7,y+7)],R,3,False)
    def gui(self,x,y,w=240,h=160,kind='names',color=B):
        self.rect(x,y,w,h,'white',color,10,2)
        self.rect(x+1,y+1,w-2,28,LB if color==B else LG,'none',9)
        for j in range(3):self.ellipse(x+12+j*13,y+11,6,6,color,'none')
        if kind=='names':
            for j in range(2):
                yy=y+48+j*51;self.ellipse(x+15,yy,26,26,LB,B,1.4)
                self.text(x+51,yy-5,w-96,36,'Emma',24,DARK)
                self.text(x+w-35,yy-5,25,36,'?',25,R,True,'center')
        elif kind=='edit':
            self.rect(x+17,y+55,w-34,46,LR,R,4,1.5)
            self.text(x+28,y+59,w-57,37,'Emma |',24,DARK)
            self.line([(x+25,y+126),(x+w-27,y+126)],'#D7DEE2',2,False)
        else:
            self.ico('files',x+15,y+43,31,G)
            self.line([(x+64,y+53),(x+w-25,y+53)],'#C3D7CD',3,False)
            self.line([(x+64,y+69),(x+w-43,y+69)],'#C3D7CD',3,False)
            self.ellipse(x+20,y+99,31,31,LG,G,1.5)
            self.text(x+66,y+96,w-80,37,'Author',24,G,True)
            self.line([(x+35,y+133),(x+35,y+h-17),(x+w-32,y+h-17)],G,1.6,False)
    def net(self,x,y,w=160,h=105,edit=False,c=P):
        pts=[(x,y+h/2),(x+w*.5,y),(x+w,y+h/2),(x+w*.5,y+h)]
        for a,b in [(0,1),(1,2),(0,3),(3,2)]:self.line([pts[a],pts[b]],c,2.4,False)
        if edit:self.line([pts[1],pts[3]],Y,3,True)
        for xx,yy in pts:self.ellipse(xx-13,yy-13,26,26,'white',c,2.4)
    def traces(self,x,y,w=250):
        for j in range(3):
            xx=x+j*84;self.rect(xx,y,66,58,'white',P,6,1.7)
            self.line([(xx+10,y+17),(xx+56,y+17)],P,3,False)
            for k in range(2):self.line([(xx+10,y+31+k*11),(xx+44,y+31+k*11)],'#CBD1DC',2,False)
            self.ellipse(xx+26,y+78,13,13,LP,P,1.5)
            if j<2:self.line([(xx+40,y+84),(xx+103,y+84)],P,2,True)
    def pair(self,x,y,w=260):
        self.rect(x+w/2-38,y,76,42,LB,B,5,1.5);self.ico('scan-eye',x+w/2-15,y+6,30,B)
        self.line([(x+w/2,y+42),(x+w/2,y+61),(x+58,y+61),(x+58,y+76)],P,2)
        self.line([(x+w/2,y+61),(x+w-58,y+61),(x+w-58,y+76)],P,2)
        for xx,c in [(x,B),(x+w-116,P)]:
            self.rect(xx,y+80,116,70,LB if c==B else LP,'none',7)
            self.net(xx+19,y+95,78,39,c=c)
            self.ico('mouse-pointer-click',xx+44,y+165,31,c)
        self.text(x,y+205,w,35,'Same input · next action',23,MUTED,align='center')
    def finish(self,slug,title,w,h):
        self.text(45,h-48,w-90,33,'Schematic GUI / graphs  ·  Graph fixed within a task  ·  Local memory resets  ·  Fixed model weights',23,MUTED,align='center')
        dest=self.save(slug,title,w,h)
        svg=(dest/'Figure3.svg').read_text(encoding='utf-8');tree=ET.parse(dest/'Figure3.drawio');rt=tree.getroot().find('.//root');fits=[]
        for o in self.items:
            if o['kind']!='text':continue
            font='Georgia' if o['serif'] else 'Calibri'
            svg=re.sub(r'(<text id="'+o['id']+r'"[^>]*font-family=")[^"]+',lambda m:m[1]+font,svg)
            cell=rt.find("mxCell[@id='"+o['id']+"']");cell.set('style',re.sub(r'fontFamily=[^;]+','fontFamily='+font,cell.get('style')))
            fn='georgiab.ttf' if o['serif'] and o['bold'] else 'georgia.ttf' if o['serif'] else 'calibrib.ttf' if o['bold'] else 'calibri.ttf'
            ff=ImageFont.truetype('C:/Windows/Fonts/'+fn,o['size'])
            for s in o['s'].split('\n'):
                if ff.getlength(s)>o['w']+1:fits.append([o['id'],s,ff.getlength(s),o['w']])
        extra=[]
        for i,(name,x,y,size,color) in enumerate(self.icons):
            el=ET.fromstring((ROOT/'icon-assets'/('lucide-'+name+'.svg')).read_text(encoding='utf-8'))
            el.set('width',str(size));el.set('height',str(size));el.set('stroke-width','1.7')
            raw=ET.tostring(el,encoding='unicode').replace('ns0:','').replace(':ns0','').replace('currentColor',color)
            extra.append(raw.replace('<svg ',f'<svg x="{x}" y="{y}" ',1))
            c=ET.SubElement(rt,'mxCell',id='icon'+str(i),vertex='1',parent='1',style='shape=image;aspect=fixed;image=data:image/svg+xml,'+urllib.parse.quote(raw,safe='')+';')
            ET.SubElement(c,'mxGeometry',x=str(x),y=str(y),width=str(size),height=str(size),attrib={'as':'geometry'})
        (dest/'Figure3.svg').write_text(svg.replace('</svg>','\n'.join(extra)+'\n</svg>'),encoding='utf-8');tree.write(dest/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
        (dest/'text-fit.json').write_text(json.dumps(fits,indent=2),encoding='utf-8')
        (dest/'design-notes.txt').write_text('Mechanism adapted from established Figure3 review-author example. H0 predicts an author relation but reveals inline editing; evidence leads to H1 review detail. Completed training traces propose a graph; paired local next-action executability check uses frozen input, zero GUI rollout. Adopt candidate or retain parent at next task. Graph drawings are illustrative, not actual learned graphs. Lucide icons from ../../icon-assets with retained original license. Small labels are preview-scale adaptations. Editable geometric objects and text in drawio; icons replaceable vector objects; SVG retains editable paths.',encoding='utf-8')
        print(slug,'font-fit',fits)
        return dest

def split_map():
    f=Graphic();f.text(55,30,1500,58,'01   Route map × evolution wheel',37,DARK,True,serif=True)
    f.rect(40,115,990,820,LB,'none',32);f.rect(1060,115,700,820,LP,'none',32)
    f.label2(75,137,880,'Explore within a task',B,31)
    f.label2(1090,137,640,'Evolve between tasks',P,31)
    f.gui(90,370,240,166);f.label2(80,553,260,'Author unknown',B)
    f.line([(330,452),(402,452),(402,292),(505,292)],B,3.4)
    f.line([(330,452),(402,452),(402,692),(505,692)],G,3.4,dash=True)
    f.ellipse(486,258,70,70,'white',R,3);f.text(486,270,70,44,'H₀',29,R,True,'center')
    f.ellipse(486,657,70,70,'white',G,3);f.text(486,670,70,44,'H₁',29,G,True,'center')
    f.line([(556,292),(657,292)],R,3.4);f.line([(556,692),(657,692)],G,3.4)
    f.gui(658,212,300,178,'edit',R);f.cross(938,222);f.label2(630,409,360,'Inline edit ≠ author',R)
    f.gui(658,603,300,178,'review',G);f.tick(938,613);f.label2(650,793,320,'Review → author → email',G,25)
    f.line([(807,455),(807,510),(522,510),(522,657)],R,3.2)
    f.badge(630,490,180,'Revise route',R,LR,26)
    f.ico('notebook-pen',105,742,65,Y);f.label2(82,818,280,'Local lesson',Y)
    f.line([(658,737),(580,737),(580,849),(355,849)],Y,2.5,dash=True)
    f.line([(220,740),(220,660),(355,660),(355,485)],Y,2.5,dash=True)
    # Four distinct glyph clusters form a visual evolution ring.
    f.traces(1292,230);f.label2(1268,333,300,'Traces',P)
    f.net(1543,472,126,100,True);f.label2(1480,590,250,'Propose G′',P)
    f.pair(1290,656,260);f.label2(1268,900,300,'Paired check',P,25)
    f.net(1116,486,120,90);f.label2(1080,596,230,'Adopt / retain',Y,25)
    f.line([(1510,290),(1668,290),(1668,435)],P,3.4)
    f.line([(1620,630),(1620,744),(1575,744)],P,3.4)
    f.line([(1275,747),(1165,747),(1165,635)],P,3.4)
    # Return through the next task before collecting new traces.
    f.line([(958,692),(1044,692),(1044,211),(1250,211),(1250,259),(1292,259)],P,2.5,dash=True)
    f.text(774,963,780,40,'Next task',27,Y,True,'center')
    f.line([(1116,531),(1080,531),(1080,995),(65,995),(65,500),(90,500)],Y,3,dash=True)
    return f.finish('11-map-wheel','路线地图与进化轮',1800,1090)

def storyboard():
    f=Graphic();f.text(55,30,1550,60,'02   Observe → reconsider → resolve',37,DARK,True,serif=True)
    for x,fill,num,title in [(55,LB,'1','Ambiguity'),(635,LR,'2','Contradiction'),(1215,LG,'3','New evidence')]:
        f.rect(x,145,530,410,fill,'none',28)
        f.ellipse(x+25,171,44,44,'white','none');f.text(x+25,174,44,36,num,27,DARK,True,'center')
        f.text(x+85,169,420,47,title,31,DARK,True)
    f.gui(195,251,250,180);f.label2(100,474,440,'Who wrote this review?',B,28)
    f.gui(775,251,250,180,'edit',R);f.cross(1020,255);f.label2(680,474,440,'H₀: profile → inline edit',R,28)
    f.gui(1355,251,250,180,'review',G);f.tick(1600,255);f.label2(1250,474,460,'H₁: review → author → email',G,27)
    f.line([(585,350),(635,350)],B,4);f.line([(1165,350),(1215,350)],G,4)
    f.ico('route',1093,590,48,G);f.text(757,592,320,42,'Revise with evidence',28,G,True,'center')
    f.line([(900,555),(900,572),(1480,572),(1480,555)],G,2.8)
    f.ico('notebook-pen',78,585,48,Y);f.text(142,590,450,42,'Local lesson',28,Y,True)
    f.line([(190,581),(190,555)],Y,2.5,dash=True)
    f.line([(1500,555),(1765,555),(1765,805),(1715,805)],P,3,dash=True)
    f.text(55,678,1400,48,'Across training tasks',31,P,True,serif=True)
    # Visual stations replace four text boxes; arrows reverse the reading direction.
    f.traces(1440,770);f.label2(1385,895,350,'Traces',P,29)
    f.net(1120,772,175,115,True);f.label2(1065,906,300,'Propose G′',P,29)
    f.pair(650,738,270);f.label2(635,995,300,'Paired check · zero GUI',P,25)
    f.net(210,780,175,105);f.label2(145,915,310,'Adopt / retain',Y,29)
    for a,b in [(1398,1330),(1040,950),(600,440)]:f.line([(a,828),(b,828)],P,3.4)
    f.line([(290,969),(290,1044),(30,1044),(30,350),(55,350)],Y,3,dash=True)
    f.text(78,1053,200,38,'Next task',25,Y,True)
    return f.finish('12-three-scenes','三幕分镜与反向进化轨',1800,1140)

def orbit():
    f=Graphic();f.text(55,28,1530,59,'03   A task at the centre of adaptation',37,DARK,True,serif=True)
    # Large circular field is an intentional visual metaphor, not a plotted quantity.
    f.ellipse(325,175,1110,710,LB,'none')
    f.ellipse(520,330,715,400,'white','none')
    f.gui(735,429,280,183);f.label2(670,637,410,'Identify the review’s author',B,27)
    f.rect(548,237,290,92,LR,'none',16);f.label2(558,245,270,'H₀ · Profile',R,28)
    f.text(558,286,270,35,'Inline edit',24,R,align='center');f.cross(828,245)
    f.rect(998,237,290,92,LG,'none',16);f.label2(1008,245,270,'H₁ · Review detail',G,27)
    f.text(1008,286,270,35,'Author → email',24,G,align='center');f.tick(1280,245)
    f.line([(838,283),(998,283)],G,3.4);f.label2(838,218,160,'Revise',G,25)
    f.line([(735,484),(470,484),(470,283),(548,283)],B,3.2)
    f.line([(1152,329),(1152,516),(1015,516)],G,3.2)
    f.ico('notebook-pen',850,763,52,Y);f.label2(706,819,340,'Task-local lesson',Y,27)
    f.line([(1152,450),(1190,450),(1190,792),(922,792)],Y,2.4,dash=True)
    f.line([(829,792),(590,792),(590,600),(735,600)],Y,2.4,dash=True)
    # Outer learning loop in four corner islands, linked around the task.
    f.rect(1385,144,355,265,LP,'none',24);f.traces(1435,200);f.label2(1410,322,305,'1  Traces',P,29)
    f.rect(1385,757,355,258,LP,'none',24);f.net(1473,811,160,100,True);f.label2(1410,941,305,'2  Propose G′',P,29)
    f.rect(56,741,355,318,LP,'none',24);f.pair(100,771,267);f.label2(75,1010,320,'3  Paired check',P,25)
    f.rect(56,145,355,265,LY,'none',24);f.net(146,194,160,100);f.label2(75,328,320,'4  Adopt / retain',Y,28)
    f.line([(1562,409),(1562,757)],P,3.5);f.text(1580,536,180,70,'Graph\nproposal',25,P)
    f.line([(1385,920),(1040,920),(1040,1010),(411,1010)],P,3.5)
    f.line([(232,741),(232,410)],P,3.5)
    # Selected graph binds the next task; task completion returns new traces.
    f.line([(411,308),(450,308),(450,525),(735,525)],Y,2.7,dash=True)
    f.text(270,526,200,72,'Next\ntask',25,Y,True,'center')
    f.line([(1289,285),(1340,285),(1340,230),(1385,230)],P,2.7,dash=True)
    f.text(640,1048,620,35,'Same frozen input · next action only · zero GUI',24,MUTED,align='center')
    return f.finish('13-nested-islands','中心任务与外层进化岛',1800,1160)

if __name__=='__main__':
    split_map();storyboard();orbit()

