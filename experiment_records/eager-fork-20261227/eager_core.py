"""EAGer-adapt over the first decision's textual plan. No task feedback."""
from math import exp,log,isfinite
from collections import deque

THETA=2.4
MAXTOK=512
TOPK=20
T=1.3
PROMPT=("Before resuming this task, give a concise working plan for the next actions, in English, "
        "using only the task and the existing observations. Keep it under 180 words. "
        "No tools are available during this planning step. Return just the plan, not a final answer.")
def percentile(seq):
    if not seq:return 0.
    a=sorted(seq);i=.99*(len(a)-1);n=int(i)
    return a[n]+(i-n)*(a[min(n+1,len(a)-1)]-a[n])

def octets(x):
    a=x.get('bytes')
    return bytes(a) if a is not None else x['token'].encode('utf-8')
def distribution(x):
    tops=sorted(x['top_logprobs'],key=lambda v:-v['logprob'])[:TOPK]
    if len(tops)<1 or not all(isfinite(v['logprob']) for v in tops):
        raise ValueError('bad token distribution')
    p=[exp(v['logprob']-tops[0]['logprob']) for v in tops]
    z=sum(p)
    return -sum((v/z)*log(v/z) for v in p if v>0),tops
def generate(call,m,threshold=THETA):
    if not (1<=m<=30):raise ValueError('invalid candidate limit')
    pending=deque([('',0,'r',[])])
    history=[];finished=[];splits=[];skipped=0;peak=0;measured=0
    while pending:
        prefix,offset,path,parents=pending.popleft()
        scan=len(finished)+len(pending)+1<m
        text,tokens,uid=call(path,prefix,MAXTOK-offset,scan)
        chain=parents+[uid]
        if scan:
            if not tokens or b''.join(octets(t) for t in tokens)!=text.encode('utf8'):
                raise ValueError('candidate bytes drift')
            prior=bytearray(prefix.encode('utf8'))
            for i,tok in enumerate(tokens[:1000]):
                h,top=distribution(tok)
                measured+=1;peak=max(peak,h)
                cutoff=max(threshold,percentile(history)) if h>threshold else threshold
                history.append(h)
                if h>cutoff and len(top)>=2 and offset+i+1<MAXTOK:
                    try:
                        choices=[(prior+octets(t)).decode('utf-8') for t in top[:2]]
                    except UnicodeDecodeError:
                        choices=[]
                    if len(set(choices))==2 and all(v and '\ufffd' not in v and '<｜' not in v for v in choices):
                        splits.append(dict(node=path,index=offset+i,entropy=h,cutoff=cutoff,uid=uid,
                                           retained_tokens=i,discarded_suffix=len(tokens)-i))
                        for j,v in enumerate(choices):
                            pending.append((v,offset+i+1,path+str(j),chain))
                        break
                    skipped+=1
                prior.extend(octets(tok))
            else:
                finished.append(dict(plan=prefix+text,leaf=path,calls=chain))
                continue
            continue
        finished.append(dict(plan=prefix+text,leaf=path,calls=chain))
    if not all(i['plan'].strip() for i in finished) or len(finished)!=1+len(splits) or len(finished)>m:
        raise ValueError('invalid leaf')
    return dict(leaves=finished,splits=splits,measured=measured,peak=peak,nonrepresentable=skipped,limit=m)

def allocate(counts,m):
    if not all(0<x<=m for x in counts.values()):raise ValueError('bad stage counts')
    full=sorted(k for k,n in counts.items() if n==m)
    b=min(2*m,len(counts)*m-sum(counts.values()))
    if not full:return {}
    q,r=divmod(b,len(full))
    return {k:q+int(i<r) for i,k in enumerate(full) if q or i<r}
