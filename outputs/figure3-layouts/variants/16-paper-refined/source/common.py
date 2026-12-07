from pathlib import Path
import json, math

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'engine_base.py'
ns={'__file__':str(SOURCE)}
exec(SOURCE.read_text(encoding='utf-8').split('\nf=Drawing()')[0],ns)
Drawing=ns['Drawing']
INK=ns['INK'];MUTED=ns['MUTED'];BLUE=ns['BLUE'];GREEN=ns['GREEN'];RED=ns['RED'];PURPLE=ns['PURPLE']
PB=ns['PB'];PG=ns['PG'];PR=ns['PR'];PP=ns['PP'];LINE=ns['LINE']
GOLD='#9A7C38';PY='#FFFAEA'

class Fig(Drawing):
    def title(self,s,sub='',w=1600):
        self.text(45,25,w-90,50,s,36,INK,True,serif=True)
        if sub:self.text(46,80,w-92,36,sub,25,MUTED)
    def label(self,x,y,w,s,color=BLUE,size=27):
        self.text(x,y,w,40,s,size,color,True)
    def card(self,x,y,w,h,title,body='',color=BLUE,fill='white',size=25):
        k=self.rect(x,y,w,h,fill,color,13,2)
        self.text(x+16,y+10,w-32,39,title,28,color,True)
        if body:self.text(x+16,y+57,w-32,h-67,body,size)
        return k
    def badge(self,x,y,w,s,color=BLUE,fill=PB,size=24):
        self.rect(x,y,w,38,fill,'none',8);self.text(x+8,y+2,w-16,34,s,size,color,True,'center')
    def graphpair(self,x,y,w=400,h=170):
        self.text(x,y,w,32,'Illustrative workflow edit',24,MUTED,align='center')
        a=self.node(x+45,y+92,'S',BLUE,PB,50)
        self.line([(x+75,y+92),(x+130,y+92)],PURPLE,2.5)
        p=self.node(x+w*.48,y+65,'P',PURPLE,PP,50)
        s=self.node(x+w*.86,y+65,'S',BLUE,PB,50)
        m=self.node(x+w*.67,y+139,'M',PURPLE,PP,50)
        self.line([(x+w*.48+25,y+65),(x+w*.86-25,y+65)],PURPLE,2.4,source=p,target=s)
        self.line([(x+w*.86-16,y+85),(x+w*.67+16,y+119)],PURPLE,2.4,source=s,target=m)
        self.line([(x+w*.67-16,y+119),(x+w*.48+16,y+85)],PURPLE,2.4,source=m,target=p)
    def paired(self,x,y,w=400,h=190):
        self.rect(x,y,w,h,'white',PURPLE,12,2)
        self.text(x+12,y+8,w-24,36,'Same frozen real input',26,PURPLE,True,'center')
        bw=(w-56)/2
        self.rect(x+16,y+67,bw,49,PB,BLUE,7)
        self.rect(x+40+bw,y+67,bw,49,PP,PURPLE,7)
        self.text(x+20,y+71,bw-8,41,'Parent',25,BLUE,True,'center')
        self.text(x+44+bw,y+71,bw-8,41,'Candidate',25,PURPLE,True,'center')
        self.line([(x+16+bw/2,y+45),(x+16+bw/2,y+67)],PURPLE,2)
        self.line([(x+40+bw*1.5,y+45),(x+40+bw*1.5,y+67)],PURPLE,2)
        self.text(x+10,y+129,w-20,h-138,'Next action only\nLocal executability · zero GUI',24,MUTED,align='center')
    def customers(self,x,y,w=300,h=170):
        k=self.screen(x,y,w,h,'Customers')
        for i in range(2):
            self.rect(x+15,y+60+i*48,w-30,37,PB,'none',4)
            self.text(x+28,y+61+i*48,w*.55,34,'Emma',26)
            self.text(x+w-65,y+61+i*48,40,34,'?',26,BLUE,True,'center')
        return k
    def footer(self,y,w=1600):
        self.text(45,y,w-90,32,'Task-local experience resets each task  ·  Graph fixed within a task  ·  Model weights fixed',23,MUTED,align='center')
        self.text(45,y+33,w-90,31,'S: Solver  ·  P: Planner  ·  M: Monitor  ·  GUI and graph examples are schematic',23,MUTED,align='center')
    def save(self,slug,label,w=1600,h=1050):
        dest=ROOT/'variants'/slug;dest.mkdir(parents=True,exist_ok=True)
        ns.update(ROOT=dest,W=w,H=h)
        self.export()
        (dest/'layout.json').write_text(json.dumps({'slug':slug,'label':label,'width':w,'height':h,'objects':len(self.items)},ensure_ascii=False,indent=2),encoding='utf-8')
        return dest
