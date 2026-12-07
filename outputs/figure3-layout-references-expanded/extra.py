from collect import *
PAPERS.update({'agentfly':'2508.16153','rema':'2503.09501','rise':'2407.18219','steca':'2502.14276'})
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
 for r in ex.map(fetch,[(n,i) for n,i in PAPERS.items() if not (ROOT/(n+'.pdf')).exists()]):print(r,flush=True)
(ROOT/'papers.json').write_text(json.dumps(PAPERS),encoding='utf-8')
