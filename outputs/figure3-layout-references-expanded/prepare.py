from pathlib import Path
import json,hashlib
import pypdfium2 as pdfium
from PIL import Image,ImageChops,ImageDraw
ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'mechanism-figures'/'agents'
cs=json.loads((ROOT/'candidates.json').read_text(encoding='utf-8'))
selected=[44,39,37,65,64,9,3,4,12,17,16,41,54,28,29,31,20,21,25,26,27,33,34,36,47,51,53,55,56,59,60,61,5,8,14,19,40,43,45,48,49]
topfix={19:12,31:20,33:10,37:15,39:6,43:12,53:8,54:8,59:16,60:20,61:16}
records=[]
def crop(r):
 d=pdfium.PdfDocument(ROOT/(r['paper']+'.pdf'));im=d[r['page']-1].render(scale=5).to_pil().convert('RGB');im=im.crop(tuple(round(v*5) for v in r['box']));d.close()
 diff=ImageChops.difference(im,Image.new('RGB',im.size,'white'));bbox=diff.getbbox()
 if bbox:im=im.crop((max(0,bbox[0]-12),max(0,bbox[1]-12),min(im.width,bbox[2]+12),min(im.height,bbox[3]+12)))
 target=ROOT/f"new-{len(records)+1:03d}.png";im.save(target);r['path']=str(target);r['new_this_round']=True;records.append(r)
for id in selected:
 c=cs[id];b=list(c['box']);b[1]+=topfix.get(id,0)
 if id==43:b[0]=54
 crop(dict(paper=c['paper'],url='https://arxiv.org/pdf/'+c['arxiv'],page=c['page'],figure=c['number'],box=b))
for n,p,f,b in [('uitars',7,2,[88,74,520,314]),('uitars',9,3,[90,80,522,321]),('mobileagentv2',4,2,[105,65,505,225])]:
 ids=json.loads((ROOT/'papers.json').read_text(encoding='utf-8'));crop(dict(paper=n,url='https://arxiv.org/pdf/'+ids[n],page=p,figure=f,box=b))
old=json.loads((OLD/'final-sources.json').read_text(encoding='utf-8'))
oldids=[3,5,7,8,10,12,13,14,22,23,24,25,27,28,29,30,31,32,33,35,36,38,41,45,47,48,49,50,51,52,54,55,56,57,58,59,60,61,63,64,65,66,67,68,72,73,74,75,76,78,80,81,82,83,85,88]
for n in oldids:
 r=dict(old[n-1]);r['previous_collection_index']=n;r['new_this_round']=False;records.append(r)
prior=json.loads((ROOT.parent/'figure3-layout-references'/'sources.json').read_text(encoding='utf-8'))
for r in prior:
 if (r['paper'],r['figure']) in [('aflow',3),('agentsquare',3)]:r=dict(r);r['new_this_round']=False;records.append(r)
for i,r in enumerate(records):r['document_page']=i+1;r['image_sha256']=hashlib.sha256(Path(r['path']).read_bytes()).hexdigest()
assert len({(r['paper'],r['figure']) for r in records})==len(records)
(ROOT/'sources.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
for start in range(0,44,8):
 sh=Image.new('RGB',(1800,1400),'#ddd');dr=ImageDraw.Draw(sh)
 for j,r in enumerate(records[start:start+8]):
  im=Image.open(r['path']);im.thumbnail((880,310));x=j%2*900;y=j//2*350;sh.paste(im,(x+10,y+25));dr.text((x+10,y+5),str(r['document_page'])+' '+r['paper']+' fig'+str(r['figure']),fill='black')
 sh.save(ROOT/f'new-review-{start//8}.jpg',quality=90)
print(json.dumps({'figures':len(records),'new':sum(r['new_this_round'] for r in records),'papers':len({r['paper'] for r in records})}))
