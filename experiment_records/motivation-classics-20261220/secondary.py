"""Wait for main solves to drain, then run the predeclared proposals only."""
from bank import *
from probes import probe
def main():
    lock=singleton('secondary')
    plan=mkplan()
    while True:
        s=read(ROOT/'dispatch.json')
        assert s['plan']==plan['id']
        if (ROOT/'HOLD').exists():return
        if not s['active'] and not P('/proc',str(s['pid'])).exists():break
        time.sleep(15)
    dispatch_lock=singleton('manager')
    ready=[t for t in plan['tasks'] if all(solved(a,t) for a in ('fixed','ead','rb'))]
    print(now(),'paired tasks eligible',len(ready),flush=True)
    summary=dict(plan=plan['id'],eligible=ready,complete={},errors={})
    with cf.ThreadPoolExecutor(6) as pool:
        pending={pool.submit(probe,t,plan,Metered):t for t in ready}
        for f in cf.as_completed(pending):
            t=pending[f]
            try:
                v=f.result()
                summary['complete'][t]=dict(cells=len(v['cells']),missing=len(v['missing']),cost=v['probe_spent'])
                print(now(),t,'probes',summary['complete'][t],flush=True)
            except Exception as e:
                summary['errors'][t]=redact(e)
                print(now(),t,'incomplete',redact(e),flush=True)
            save(ROOT/'secondary.json',summary)
if __name__=='__main__':main()

