from pathlib import Path
import json
from PIL import ImageFont
R=Path(__file__).resolve().parent
def intersection(a,b,r):
    x1,y1=a;x2,y2=b;rx,ry,rw,rh=r
    if x1==x2:return rx<x1<rx+rw and max(min(y1,y2),ry)<min(max(y1,y2),ry+rh)
    if y1==y2:return ry<y1<ry+rh and max(min(x1,x2),rx)<min(max(x1,x2),rx+rw)
    return False
errors=[]
for p in sorted((R/'geometry').glob('*.json')):
    items=json.loads(p.read_text(encoding='utf8'));boxes=[]
    for t in items:
        if t['kind']!='text' or not t['s']:continue
        font=ImageFont.truetype('C:/Windows/Fonts/'+(('comicbd.ttf' if t['bold'] else 'comic.ttf') if t['serif'] else ('timesbd.ttf' if t['bold'] else 'times.ttf')),t['size'])
        lines=t['s'].split('\n');lh=t['size']*1.24;top=t['y']+(t['h']-len(lines)*lh)/2
        for j,line in enumerate(lines):
            w=font.getlength(line);x=t['x']+(t['w']-w)/2 if t['align']=='center' else t['x']
            boxes.append((t['id'],line,(x,top+j*lh+3,w,t['size'])))
    found=[]
    for l in items:
        if l['kind']!='line':continue
        for tid,line,r in boxes:
            if any(intersection(a,b,r) for a,b in zip(l['pts'],l['pts'][1:])):found.append({'edge':l['id'],'text':line,'pts':l['pts']})
    errors.append({'file':p.name,'collisions':found})
(R/'collision-review.json').write_text(json.dumps(errors,indent=2),encoding='utf8')
print(json.dumps(errors,indent=2))

