from pathlib import Path
import urllib.request,concurrent.futures,json,sys
ROOT=Path(__file__).resolve().parent
PAPERS={'evoagentx':'2507.03616','agents2':'2504.00906','uitars':'2501.12326','agentgym':'2406.04151','mobileagentv2':'2406.01014','agents':'2410.08164','osgenesis':'2412.19723','agentlightning':'2508.03680','agentoccam':'2410.13825','agentgen':'2408.00764','webrl':'2411.02337','agents4':'2610.28601','amem':'2502.12110','mobileagente':'2501.11733','digirl':'2406.11896'}
def fetch(item):
 n,id=item;p=ROOT/(n+'.pdf')
 if p.exists():return n,'cached'
 try:
  req=urllib.request.Request('https://arxiv.org/pdf/'+id,headers={'User-Agent':'Mozilla/5.0'})
  data=urllib.request.urlopen(req,timeout=65).read()
  assert data.startswith(b'%PDF'),data[:50]
  p.write_bytes(data);return n,len(data)
 except Exception as e:return n,str(e)
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
  for r in ex.map(fetch,PAPERS.items()):print(r,flush=True)
 (ROOT/'papers.json').write_text(json.dumps(PAPERS),encoding='utf-8')
