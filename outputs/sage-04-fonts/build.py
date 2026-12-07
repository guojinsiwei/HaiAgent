from engine import *
from copy import deepcopy
import hashlib

FONTS={
 'Arial':('arial.ttf','arialbd.ttf'), 'Georgia':('georgia.ttf','georgiab.ttf'),
 'Segoe Print':('segoepr.ttf','segoeprb.ttf'), 'Segoe UI':('segoeui.ttf','segoeuib.ttf'),
 'Calibri':('calibri.ttf','calibrib.ttf'), 'Cambria':('cambria.ttc','cambriab.ttf'),
 'Candara':('Candara.ttf','Candarab.ttf'), 'Times New Roman':('times.ttf','timesbd.ttf'),
 'Comic Sans MS':('comic.ttf','comicbd.ttf')}

# Semantic color groups retain the same role throughout all variants.
GROUPS={
 'ink':['#242722'], 'edge':['#536E80'], 'flow':['#597949','#6F8B55'],
 'accent':['#B07A26'], 'reject':['#B56E5E','#C1735B','#A65342'],
 'frame':['#9AAF7E'], 'background':['#ECEDE3'], 'header':['#B6C395'],
 'secondary':['#E3D491','#DCD29A'], 'label':['#F8F7EE'],
 'blue':['#DCE7F1','#DDE5EE','#F1F6FA'],
 'green':['#E4EACE','#DDEACB','#D8E9C5','#E8EBD4','#EDF4EA','#EEF0DB'],
 'warm':['#F9E7CB','#F7DEB2','#F4D6B7'],
 'red':['#F5D6CD','#F4D5D1','#F1DBCE','#F8E2D8'],
 'purple':['#E9DDEB','#E1D8EF'],
 'neutral':['#F5EAD8','#F5F5EE','#FBF0D7','#F2EBDD','#F6F4E7'],
 'minor':['#829D8B','#88A0AD'], 'arrowfill':['#88A568'],
 'iconblue':['#BED6E9'], 'icongreen':['#D0E2C7']}

KEYS='ink edge flow accent reject frame background header secondary label blue green warm red purple neutral minor arrowfill iconblue icongreen'.split()
def pal(s):return dict(zip(KEYS,s.split()))
PALETTES={
 'original':None,
 'blue-teal':pal('#183342 #365E78 #24736D #A66C25 #AF554E #98B6C5 #F2F6F8 #B6D5E3 #B8D9D1 #FAFCFD #E0EEF6 #E1F0E9 #F8EACF #F8E2DE #E8E3F4 #F6F8F7 #7D9DAD #86B6AE #BCD9EC #BEDCCC'),
 'teal-coral':pal('#233D3C #426D73 #20766C #AC6931 #AF514B #A3BEBA #F2F7F5 #B2D5CC #EAC5B6 #FCFCF8 #E2F0F1 #E0EDE5 #F4E8D5 #F6DED8 #EAE2EF #F8F5EC #8AA8A1 #8AB7A7 #BFDADD #C4DDCE'),
 'navy-gold':pal('#172C48 #3F5C7F #346D68 #97701E #A24F51 #A3B1C2 #F2F4F8 #BECBDC #E4D39E #FBFBFD #E0E7F2 #E4ECE2 #F6EBCF #F4E1DE #E9E2F0 #F7F5ED #8F9FAB #A4B8BA #BDCDDE #CBDAC5'),
 'lavender':pal('#352D48 #635878 #5C6E75 #976B3B #A0536D #B6AEC4 #F6F4F8 #D2C7E4 #D8CDD8 #FCFAFE #E5E9F4 #E5EDEB #F3E9D9 #F4E1E7 #ECE3F5 #F6F2F5 #A196AF #B2A8C4 #CBD1E9 #D0DFD7'),
 'terracotta':pal('#44372E #746356 #6D7858 #A36D34 #A25647 #C5B29C #F8F4ED #DEC1AA #DFD0A5 #FFFCF6 #E8E9E4 #E9EDDE #F5E7CC #F2DBD1 #EDE3E6 #F9EFE1 #B5A28B #B8BC9E #D0DAD5 #D4DDBF'),
 'sage-ivory':pal('#293B32 #4D7167 #486C51 #977542 #AA6355 #ADBFAC #F5F7F1 #C0D2B9 #DCD8B7 #FFFFF8 #E5EEE9 #EAF0DE #F5ECD6 #F3E2D9 #EBE5ED #FAF8E9 #93AA9B #A7BE96 #C7DDD4 #D3E4C2'),
 'mono':pal('#242424 #535353 #434343 #666666 #414141 #A4A4A4 #FAFAFA #D6D6D6 #E1E1E1 #FFFFFF #EFEFEF #F2F2F2 #E9E9E9 #E3E3E3 #F4F4F4 #F8F8F8 #8B8B8B #B1B1B1 #CDCDCD #DADADA'),
 'minimal':pal('#25364B #5E7186 #3C7971 #A27D36 #B5665A #CDD6DF #FFFFFF #E7EDF3 #E8EFEA #FFFFFF #F2F6FA #F1F7F1 #FCF6E9 #FBEEEB #F5F0FA #FFFFFF #A6B6C3 #B5CBC4 #D5E4EE #DCEAD6')}

VARIANTS=[
 (1,'橄榄绿 · 现代无衬线','original','Arial','Arial','standard'),
 (2,'橄榄绿 · 经典衬线','original','Georgia','Times New Roman','standard'),
 (3,'橄榄绿 · 柔和手写','original','Segoe Print','Segoe UI','standard'),
 (4,'雾蓝青绿 · 现代论文','blue-teal','Arial','Arial','thin'),
 (5,'雾蓝青绿 · 衬线论文','blue-teal','Georgia','Cambria','thin'),
 (6,'青绿珊瑚 · 清爽轻盈','teal-coral','Calibri','Calibri','round'),
 (7,'海军蓝金 · 正式稳重','navy-gold','Cambria','Cambria','square'),
 (8,'薰衣草灰 · 柔和现代','lavender','Segoe UI','Segoe UI','round'),
 (9,'陶土米沙 · 温暖纸感','terracotta','Georgia','Times New Roman','standard'),
 (10,'鼠尾草白 · 自然清淡','sage-ivory','Candara','Candara','round'),
 (11,'石墨黑白 · 灰度印刷','mono','Arial','Arial','square'),
 (12,'留白淡彩 · 极简细线','minimal','Arial','Cambria','thin')]

def make(v,source):
    n,title,palette,head,body,style=v
    f=Fig.__new__(Fig);f.num=n;f.title=title;f.items=deepcopy(source);f.notes=[]
    cmap={}
    if PALETTES[palette]:
        for key,oldcolors in GROUPS.items():
            for col in oldcolors:cmap[col]=PALETTES[palette][key]
    changes=[]
    for i,o in enumerate(f.items):
        o['id']=f'f{n}-n{i+2}'
        for key in ['color','fill','stroke']:
            if key in o:o[key]=cmap.get(o[key],o[key])
        if o['kind']=='rect':
            if style=='square' and o['r']>0:o['r']=7
            elif style=='round' and o['r']>0:o['r']=min(34,o['r']*1.2)
        if style=='thin' and o.get('sw',0)<6:o['sw']=max(1.3,o.get('sw',2)*.78)
        if o['kind']!='text':continue
        o['font']=head if o['serif'] else body
        # Handwritten source titles become semibold/bold headings in typeset alternatives.
        if o['serif'] and head!='Segoe Print' and o['size']>=27:o['bold']=True
        initial=o['size'];lines=o['s'].split('\n')
        if head in ('Segoe Print','Segoe Script') and o['s']=='Solver → GUI action → environment':o['size']=22
        fontfile=FONTS[o['font']][int(o['bold'])]
        while True:
            font=ImageFont.truetype('C:/Windows/Fonts/'+fontfile,o['size'])
            if max(font.getlength(s) for s in lines)<=o['w']-2 and len(lines)*o['size']*1.24<=o['h']+2:break
            o['size']-=1
            if o['size']<17:raise ValueError((n,o['s'],'font too small'))
        if initial!=o['size']:changes.append({'text':o['s'],'from':initial,'to':o['size']})
    return f,changes

def intersection(a,b,r):
    x1,y1=a;x2,y2=b;rx,ry,rw,rh=r
    if x1==x2:return rx<x1<rx+rw and max(min(y1,y2),ry)<min(max(y1,y2),ry+rh)
    if y1==y2:return ry<y1<ry+rh and max(min(x1,x2),rx)<min(max(x1,x2),rx+rw)
    return False

def build():
    source=json.loads((ROOT/'source-geometry.json').read_text(encoding='utf8'))
    mx=ET.Element('mxfile',host='app.diagrams.net',type='device');report=[]
    for v in VARIANTS:
        f,changes=make(v,source);boxes=[];collisions=[]
        assert [o.get('s') for o in source if o['kind']=='text']==[o.get('s') for o in f.items if o['kind']=='text']
        for original,current in zip(source,f.items):
            for key in ['x','y','w','h','pts']:
                assert original.get(key)==current.get(key)
        for t in f.items:
            if t['kind']!='text':continue
            font=ImageFont.truetype('C:/Windows/Fonts/'+FONTS[t['font']][int(t['bold'])],t['size'])
            lines=t['s'].split('\n');lh=t['size']*1.24;top=t['y']+(t['h']-len(lines)*lh)/2
            for j,line in enumerate(lines):
                w=font.getlength(line);x=t['x']+(t['w']-w)/2 if t['align']=='center' else t['x']
                boxes.append((line,(x,top+j*lh+3,w,t['size'])))
        for l in f.items:
            if l['kind']!='line':continue
            for line,r in boxes:
                if any(intersection(a,b,r) for a,b in zip(l['pts'],l['pts'][1:])):collisions.append(line)
        mx.append(f.export())
        report.append({'number':v[0],'title':v[1],'palette':v[2],'heading_font':v[3],'body_font':v[4],'line_style':v[5],'font_adjustments':changes,'line_text_collisions':collisions,'native_objects':len(f.items),'min_font_size':min(o['size'] for o in f.items if o['kind']=='text')})
    ET.indent(mx);ET.ElementTree(mx).write(OUT/'SAGE-12-styles.drawio',encoding='utf-8',xml_declaration=True)
    (ROOT/'manifest.json').write_text(json.dumps({'source_sha256':hashlib.sha256((ROOT/'source-geometry.json').read_bytes()).hexdigest(),'semantic_and_geometry_equality':True,'variants':report},ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps([{'n':r['number'],'adjusted_text':len(r['font_adjustments']),'min_size':r['min_font_size'],'collisions':r['line_text_collisions']} for r in report],indent=2))
if __name__=='__main__':build()
