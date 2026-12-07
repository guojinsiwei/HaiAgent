from pathlib import Path
from urllib.request import urlopen, Request
from concurrent.futures import ThreadPoolExecutor
import json,hashlib
out=Path(__file__).parent/'icon-assets';out.mkdir(exist_ok=True)
jobs=[]
for name in ['scan-eye','route','mouse-pointer-click','notebook-pen','monitor','network','git-compare-arrows','circle-check','repeat-2','files','bot']:
    jobs.append(('lucide',name,'https://raw.githubusercontent.com/lucide-icons/lucide/main/icons/'+name+'.svg'))
for name in ['eye','path','cursor-click','notebook','monitor','graph','scales','check-circle','arrows-clockwise','files','robot']:
    jobs.append(('phosphor',name,'https://raw.githubusercontent.com/phosphor-icons/core/main/assets/duotone/'+name+'-duotone.svg'))
jobs += [('lucide','LICENSE','https://raw.githubusercontent.com/lucide-icons/lucide/main/LICENSE'),('phosphor','LICENSE','https://raw.githubusercontent.com/phosphor-icons/core/main/LICENSE')]
def get(job):
    lib,name,url=job;dest=out/(lib+'-'+name+('' if name=='LICENSE' else '.svg'))
    data=urlopen(Request(url,headers={'User-Agent':'research-figure-design'}),timeout=30).read();dest.write_bytes(data)
    return dict(library=lib,name=name,url=url,path=str(dest),sha256=hashlib.sha256(data).hexdigest())
with ThreadPoolExecutor(max_workers=6) as pool:
    records=list(pool.map(get,jobs))
(out/'sources.json').write_text(json.dumps(records,indent=2),encoding='utf8')
print('Downloaded',len(records),'SVG assets and license files')
