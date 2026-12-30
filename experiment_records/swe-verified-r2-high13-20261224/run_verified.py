"""Retry only a missing DNS answer before connection. No changes to model POST handling."""
import hashlib,json,runpy,sys,time
from pathlib import Path
import official_route as route

base=Path(__file__).resolve().parent
ref='51611968d6a9eae525ae4467d4dc62e7658a398432879da157a8e7b8e3f986a9'
original=route._dns_proof
def proof():
    for attempt in range(6):
        try:
            r=original()
        except route.RouteError as e:
            if str(e)!='Guangdong pin absent from official DNS chain' or attempt==5:raise
            print(route._utc(),'No pinned address in answer, no POST, DNS recheck',attempt+1,flush=True)
            time.sleep(3)
        else:
            if r['pinned']!=route.PIN or route.PIN not in r['answers']:raise route.RouteError('Unconfirmed peer')
            return r

if __name__=='__main__':
    assert base==Path.cwd() and route.PIN=='offline-peer-8.invalid' and route.HOST=='api.deepseek.com'
    assert json.loads((base/'design.json').read_bytes())['id']==ref
    assert not any((base/p).exists() for p in ('runs','launched.json','dispatch.pid','HOLD'))
    assert not list(base.rglob('physical.jsonl'))
    route._dns_proof=proof
    print(route._utc(),'DNS-only retry guard',hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),flush=True)
    sys.argv=['high13.py','run']
    runpy.run_path(str(base/'high13.py'),run_name='__main__')
