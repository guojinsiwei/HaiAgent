from pathlib import Path
import json,hashlib
import pypdfium2 as p
r=Path(__file__).resolve().parent
rs=json.loads((r/'sources.json').read_text(encoding='utf-8'))
d=p.PdfDocument(r.parent/'mechanism-figures'/'agents'/'agentworkflowmemory.pdf')
im=d[2].render(scale=5).to_pil().convert('RGB');box=[332,601,507,703];im=im.crop(tuple(round(v*5) for v in box));out=r/'awm-figure3-fixed.png';im.save(out)
for row in rs:
 if row['paper']=='agentworkflowmemory' and row['figure']==3:row['path']=str(out);row['box']=box;row.pop('crop',None);row['image_sha256']=hashlib.sha256(out.read_bytes()).hexdigest()
(r/'sources.json').write_text(json.dumps(rs,ensure_ascii=False,indent=2),encoding='utf-8')
