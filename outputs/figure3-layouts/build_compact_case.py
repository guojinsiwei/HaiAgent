"""Figure 3. Three aligned observations from WebArena Verified task 244."""
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET
from build_real_case import Case

INK = '#192D32'
MUTED = '#57696D'
FAINT = '#DCE2E0'
BLUE = '#197EAC'
GREEN = '#43823B'
VIOLET = '#9A4D97'
RED = '#B74A3F'
WHITE = '#FFFFFF'
WIDTH, HEIGHT = 930, 792
LEFT, RIGHT, CARD = 12, 469, 449
ROWS = [(91, 185), (282, 191), (479, 302)]


class CompactCase(Case):
    def label(self, x, y, width, value, size=19, color=INK, bold=True, align='left'):
        return self.txt(x, y, width, math.ceil(size * 1.28), value, size, bold, color, align)

    def dot(self, x, y, color, radius=7):
        self.ellipse(x-radius, y-radius, radius*2, radius*2, color, WHITE, 1.1)

    def person(self, x, y, color, radius=15):
        self.ellipse(x-radius, y-radius, radius*2, radius*2, color, 'none', 0)
        self.ellipse(x-radius*.25, y-radius*.64, radius*.5, radius*.5, WHITE, 'none', 0)
        self.rect(x-radius*.52, y+radius*.03, radius*1.04, radius*.51, WHITE, 'none', radius*.23, 0)

    def path(self, points, color, *, dashed=False, weight=3.6, arrow=True):
        self.line(points, color, weight, arrow, dashed)

    def envelope(self, x, y, width, color):
        height = width*.69
        self.rect(x, y, width, height, WHITE, color, 3, 2.4)
        self.path([(x+2,y+3),(x+width/2,y+height*.60),(x+width-2,y+3)],color,weight=2.4,arrow=False)

    def check(self, x, y, radius=11):
        self.ellipse(x-radius, y-radius, radius*2, radius*2, GREEN, 'none', 0)
        self.path([(x-radius*.58,y),(x-radius*.15,y+radius*.40),(x+radius*.6,y-radius*.46)],WHITE,weight=2.8,arrow=False)

    def stop(self, x, y, radius=10):
        self.ellipse(x-radius,y-radius,radius*2,radius*2,WHITE,RED,2)
        for sign in (1,-1):
            self.path([(x-radius*.45,y-sign*radius*.45),(x+radius*.45,y+sign*radius*.45)],RED,weight=2.3,arrow=False)

    def heading(self, y, number, left_title, right_title, color):
        self.ellipse(LEFT+10,y+8,23,23,color,'none',0)
        self.label(LEFT+10,y+8,23,str(number),17,WHITE,align='center')
        self.label(LEFT+40,y+6,282,left_title,21)
        self.label(RIGHT+14,y+6,CARD-26,right_title,21)

    def token(self,x,y,width,text,color):
        for offset in (5,0):
            self.rect(x+offset,y-offset,width,35,WHITE,color,3,1.8)
        self.label(x+4,y+5,width-8,text,18,color,align='center')

    def eye(self,x,y):
        self.ellipse(x-23,y-12,46,24,WHITE,GREEN,2.8)
        self.ellipse(x-7,y-7,14,14,GREEN,'none',0)
        self.ellipse(x-3,y-4,3.5,3.5,WHITE,'none',0)

    def cursor(self,x,y,color):
        self.path([(x,y),(x+3,y+24),(x+9,y+18),(x+15,y+27),(x+19,y+24),(x+14,y+15),(x+23,y+14),(x,y)],color,weight=2.4,arrow=False)

    def route(self,y,stage):
        nodes={'review':(35,104),'customers':(130,84),'davis':(246,62),
               'lopez':(246,124),'edit':(386,62),'detail':(143,150),
               'author':(284,150),'mail':(387,150)}
        prefix={('review','customers'),('customers','davis'),('customers','lopez')}
        revised={('review','detail'),('detail','author'),('author','mail')}
        edges=[('review','customers'),('customers','davis'),('customers','lopez'),
               ('davis','edit'),('review','detail'),('detail','author'),('author','mail')]
        colors={edge:FAINT for edge in edges}
        if stage==1:
            colors.update({edge:BLUE for edge in prefix})
        elif stage==2:
            colors[('review','customers')]=BLUE
            colors[('customers','davis')]=BLUE
            colors[('davis','edit')]=GREEN
        else:
            colors.update({edge:VIOLET for edge in revised})
        node_colors={key:FAINT for key in nodes}
        for start,end in edges:
            color=colors[(start,end)]
            if color!=FAINT:
                node_colors.update({start:color,end:color})
            x1,y1=nodes[start]
            x2,y2=nodes[end]
            dx,dy=x2-x1,y2-y1
            length=math.hypot(dx,dy)
            tip=12 if end=='mail' else 8
            self.path([(LEFT+x1,y+y1),(LEFT+x2-dx/length*tip,y+y2-dy/length*tip)],
                      color,weight=4 if color!=FAINT else 2.4)
        for key,(xx,yy) in nodes.items():
            xx+=LEFT
            yy+=y
            if key=='mail':
                self.envelope(xx-12,yy-9,25,node_colors[key])
            elif key in ('davis','lopez') and stage==1:
                self.person(xx,yy,BLUE,12)
            else:
                self.dot(xx,yy,node_colors[key],7)
        if stage==1:
            self.label(LEFT+10,y+116,83,'#351',16)
            self.label(LEFT+85,y+46,103,'Customers',16)
            self.label(LEFT+269,y+37,145,'Emma Davis',17)
            self.label(LEFT+269,y+102,145,'Emma Lopez',17)
        elif stage==2:
            self.label(LEFT+308,y+94,120,'Inline edit',17,align='center')
            self.path([(LEFT+386,y+49),(LEFT+386,y+39),(LEFT+311,y+39),(LEFT+311,y+58)],GREEN,dashed=True,weight=2.5)
            self.cursor(LEFT+383,y+56,GREEN)
            self.stop(LEFT+416,y+83,9)
            self.label(LEFT+13,y+153,120,'E13–E15',15,MUTED)
        else:
            self.stop(LEFT+387,y+61,9)
            self.label(LEFT+4,y+117,90,'#351',16)
            self.label(LEFT+84,y+162,125,'Review detail',17,align='center')
            self.label(LEFT+240,y+162,90,'Author',17,align='center')


figure=CompactCase()
for offset in (0,3):
    figure.rect(LEFT+offset,9+offset,904,39,'#EAF3E1','#6A9155',4,1.6)
figure.envelope(25,21,26,GREEN)
figure.label(62,16,838,'Who gave the Olivia zip jacket its lowest rating? Find their email.',22)
figure.label(LEFT+1,58,175,'Case trace',23)
figure.label(LEFT+170,64,275,'WebArena Verified #244',15,MUTED,False,'right')
figure.label(RIGHT+1,58,220,'Mechanism',23)

for y,height in ROWS:
    figure.rect(LEFT,y,CARD,height,WHITE,'#64777A',9,1.6,True)
figure.rect(RIGHT,ROWS[0][0],CARD,ROWS[-1][0]+ROWS[-1][1]-ROWS[0][0],WHITE,'#64777A',9,1.6,True)
for y in (279,476):
    figure.path([(RIGHT+9,y),(RIGHT+CARD-9,y)],'#D7DFDE',weight=1.2,arrow=False)

for stage,(y,height),left,right,color in zip((1,2,3),ROWS,
        ('Two candidates','Name-cell loop','Reopen review #351'),
        ('Author uncertainty','Progress monitoring','Memory-guided revision'),
        (BLUE,GREEN,VIOLET)):
    figure.heading(y,stage,left,right,color)
    figure.route(y,stage)

# A recorded nickname branches into two possible people. The author link is unresolved.
y=ROWS[0][0]
x=RIGHT
figure.token(x+15,y+80,120,'#351 · Emma',BLUE)
figure.path([(x+145,y+98),(x+210,y+98)],BLUE)
figure.dot(x+221,y+98,BLUE,6)
figure.path([(x+227,y+96),(x+315,y+65)],BLUE,dashed=True)
figure.path([(x+227,y+101),(x+315,y+132)],BLUE,dashed=True)
for yy,name in ((64,'Davis'),(132,'Lopez')):
    figure.person(x+339,y+yy,BLUE,17)
    figure.label(x+363,y+yy-12,79,name,18)
figure.label(x+200,y+114,43,'?',29,RED,align='center')

# The monitor observes the same unresolved pair on both sides of the repeated action.
y=ROWS[1][0]
for left in (x+43,x+298):
    figure.person(left+13,y+86,BLUE,15)
    figure.person(left+52,y+86,BLUE,15)
    figure.label(left+63,y+66,33,'?',24,RED,align='center')
figure.eye(x+215,y+86)
figure.path([(x+144,y+86),(x+183,y+86)],GREEN,weight=3)
figure.path([(x+244,y+86),(x+285,y+86)],GREEN,weight=3)
figure.path([(x+332,y+116),(x+332,y+144),(x+80,y+144),(x+80,y+114)],GREEN,dashed=True,weight=2.6)
figure.rect(x+128,y+130,160,27,WHITE,'none',0,0)
figure.label(x+126,y+131,165,'No new evidence',18,INK,align='center')

# A retained review ID anchors the new branch. The final strip is the original F18 author field.
y=ROWS[2][0]
figure.token(x+18,y+64,124,'#351 · Emma',VIOLET)
figure.path([(x+82,y+102),(x+82,y+145)],VIOLET,weight=3)
figure.dot(x+82,y+151,BLUE,7)
figure.path([(x+89,y+149),(x+235,y+92)],FAINT,weight=2.6)
figure.dot(x+243,y+90,FAINT,7)
figure.path([(x+250,y+90),(x+337,y+90)],FAINT,weight=2.6)
figure.stop(x+350,y+90)
figure.label(x+210,y+52,152,'Name cell',16,MUTED,align='center')
figure.path([(x+89,y+151),(x+233,y+151)],VIOLET,weight=4)
figure.dot(x+244,y+151,VIOLET,7)
figure.path([(x+251,y+151),(x+340,y+151)],VIOLET,weight=4)
figure.envelope(x+347,y+140,34,VIOLET)
figure.check(x+403,y+151)
figure.label(x+167,y+163,151,'Review detail',17,VIOLET,align='center')

figure.path([(LEFT+12,y+200),(LEFT+CARD-12,y+200)],'#D7DFDE',weight=1.2,arrow=False)
figure.path([(RIGHT+12,y+200),(RIGHT+CARD-12,y+200)],'#D7DFDE',weight=1.2,arrow=False)
figure.label(LEFT+12,y+207,61,'F18',15,MUTED)
figure.label(LEFT+75,y+207,358,'E16–E18',15,MUTED,align='right')
figure.shot('F18',LEFT+9,y+236,CARD-18,52,(320,466,350,43),False)
figure.label(x+16,y+207,147,'Evidence',15,MUTED)
figure.label(x+18,y+245,65,'Olivia',18)
figure.label(x+77,y+246,26,'+',18,MUTED,align='center')
figure.label(x+109,y+244,33,'★',22,'#B88018')
figure.label(x+139,y+245,56,'1 star',17)
figure.label(x+189,y+246,25,'+',18,MUTED,align='center')
figure.person(x+230,y+259,VIOLET,13)
figure.path([(x+250,y+259),(x+273,y+259)],MUTED,weight=2)
figure.check(x+293,y+259)
figure.label(x+312,y+246,119,'Score 1',18,GREEN)

directory=figure.save_case('27-compact-case','紧凑双列案例图',WIDTH,HEIGHT)
svg_file=directory/'Figure3.svg'
svg=svg_file.read_text(encoding='utf8').replace('Figure 3. Semantic exploration and workflow self-evolution','Figure 3. Semantic exploration in WebArena Verified task 244')
svg_file.write_text(svg.replace('stroke-dasharray="9 7"','stroke-dasharray="4 3"'),encoding='utf8')
diagram=ET.fromstring((directory/'Figure3.drawio').read_text(encoding='utf8'))
diagram.find('diagram').set('name','WebArena 244')
for cell in diagram.findall('.//mxCell'):
    style=cell.get('style')
    if style:
        cell.set('style',style.replace('endSize=9','endSize=5').replace('dashPattern=9 7','dashPattern=3 2'))
ET.ElementTree(diagram).write(directory/'Figure3.drawio',encoding='utf-8',xml_declaration=True)
record=json.loads((directory/'evidence.json').read_text(encoding='utf8'))
record['mechanism_scope']='Within-task semantic exploration. E13–E15 led to visual_monitor_stalled. D3 retained task-local evidence M2/M3/M5. E16–E18 returned to the review, with F18 providing the author and email.'
record['topology']='Fixed node positions summarize semantic routes in one archived task. Colored paths highlight the observations for each stage.'
(directory/'evidence.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
