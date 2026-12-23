"""Continue the registered solves, never repeat completed jobs."""
from bank import *
import solver
from collections import Counter
def retryable(d):
    e=read(d/'failed.json')['error']
    return e in EMPTY or bool(re.search('TimeoutError|RemoteDisconnected|ConnectionResetError|IncompleteRead|HTTP (429|50[0234]|524)',e))
def main():
    guard_file=singleton('manager')
    p=mkplan()
    solver.Client=Metered
    jobs=list(map(tuple,p['primary']+p['memory']))
    assert len(set(jobs))==96
    active={};held={};retries=Counter()
    print(now(),os.getpid(),sha(P(__file__).read_bytes()),p['id'],flush=True)
    with cf.ThreadPoolExecutor(8) as pool:
        while True:
            for j,f in list(active.items()):
                if not f.done():continue
                del active[j]
                try:f.result()
                except Exception as e:
                    print(now(),'worker failed',j,redact(e),flush=True)
                    retries[j]+=1
                    if retries[j]>=2 or str(e) not in ('judge format','memory format'):held[j]=redact(e)
            mem=memories(p)
            todo=[];inc=[];stats={a:Counter() for a in ('source','fixed','ead','rb','induce')}
            for t in p['sources']:
                j=('induce',t)
                if (BANK/t/'memory.json').exists():stats['induce']['done']+=1
                elif j in held:stats['induce']['held']+=1
                elif j in active:stats['induce']['live']+=1
                elif solved('source',t):todo.append(j)
            for a,t in jobs:
                j=(a,t);lst=paths(a,t)
                if solved(*j):stats[a]['done']+=1
                elif j in active:stats[a]['live']+=1
                elif lst and not (lst[-1]/'failed.json').exists():
                    if (lst[-1]/'started.json').exists() and P('/proc',str(read(lst[-1]/'started.json')['pid'])).exists():
                        inc.append(j);stats[a]['live']+=1
                    else:held[j]='orphan';stats[a]['held']+=1
                elif lst and (len(lst)>1 or not retryable(lst[-1])):
                    held[j]=read(lst[-1]/'failed.json')['error'];stats[a]['held']+=1
                elif a!='rb' or mem:todo.append(j)
            todo.sort(key=lambda j:-2 if j[0]=='source' else -1 if j[0]=='induce' else p['tasks'].index(j[1]))
            if not (ROOT/'HOLD').exists():
                for j in todo[:max(0,8-len(active)-len(inc))]:
                    a,t=j
                    if a=='induce':active[j]=pool.submit(induce,t,p)
                    else:active[j]=pool.submit(dispatch,j,p,mem[t] if a=='rb' else '',True)
                    stats[a]['live']+=1
            snap=dict(time=now(),pid=os.getpid(),plan=p['id'],stats=stats,active=list(active)+inc,
                      held={'/'.join(k):v for k,v in held.items()},frozen=bool(mem))
            save(ROOT/'dispatch.json',snap)
            if not active and not inc:break
            time.sleep(3)
    print(now(),'manager drained',snap,flush=True)
if __name__=='__main__':main()

