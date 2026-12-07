"""Build a side-by-side backend with idempotent async lease admission."""
from pathlib import Path
import sys

JOBS='''
    def lease_start(self,body):
        key=body['job_id'];sites=body['sites']
        if not isinstance(key,str) or len(key)!=32 or any(c not in '0123456789abcdef' for c in key):raise ValueError('bad job ID')
        if not isinstance(sites,list) or not sites:raise ValueError('sites required')
        path=ROOT/'backend-jobs'/ (key+'.json')
        with self.lock:
            if path.exists():
                old=read(path)
                if old['sites']!=sites:raise ValueError('job input mismatch')
                return {'job_id':key}
            save(path,{'status':'queued','sites':sites,'created_at':time.time()})
            self.queue.submit(self.lease_run,key,sites,path)
        return {'job_id':key}
    def lease_run(self,key,sites,path):
        save(path,{'status':'waiting_cold_start','sites':sites,'at':time.time()})
        try:
            from cold_gate import cold_start
            with cold_start(stopped=lambda:(ROOT/'USER-STOP.json').exists()):
                value=self.backends.create(sites)
            save(path,{'status':'ready','sites':sites,'result':value,'at':time.time()})
        except Exception as error:
            save(path,{'status':'failed','sites':sites,'error':type(error).__name__+': '+str(error),'at':time.time()})
'''

def build(root):
    root=Path(root)
    code=(root/'service-v5.py').read_text()
    code=code.replace('import uuid','import uuid\nfrom concurrent.futures import ThreadPoolExecutor')
    code=code.replace('self.startup=threading.BoundedSemaphore(2)','self.startup=threading.BoundedSemaphore(1)')
    code=code.replace('self.sessions={};self.lock=threading.Lock();self.backends=Backends()',
         'self.sessions={};self.lock=threading.Lock();self.backends=Backends();self.queue=ThreadPoolExecutor(max_workers=1)')
    needle='    def post(self,path,body):\n'
    assert code.count(needle)==1
    code=code.replace(needle,JOBS+'\n'+needle+
        "        if path=='/lease/start':return self.lease_start(body)\n"+
        "        if path=='/lease/poll':\n"+
        "            key=body['job_id']\n"+
        "            if len(key)!=32 or any(c not in '0123456789abcdef' for c in key):raise ValueError('bad job ID')\n"+
        "            return read(ROOT/'backend-jobs'/(key+'.json'))\n")
    code=code.replace('started+180','started+600').replace("'timeout','190','python3'","'timeout','610','python3'").replace('timeout=210','timeout=630')
    code=code.replace("('0.0.0.0',21983)","('0.0.0.0',21984)")
    compile(code,'service-v6.py','exec')
    target=root/'service-v6.py'
    assert not target.exists()
    target.write_text(code)
    print('prepared',target)

if __name__=='__main__':build(sys.argv[1])
