"""Materialize a prefix exactly once on a disposable offline SWE sandbox, then fork its immutable image."""
import concurrent.futures as futures
import fcntl, hashlib, json, os, re, threading, uuid
from collections import Counter
from pathlib import Path
from wire import ROOT, now, sha, serial, read, save, log
from env_swe import BASH, FLAGS, docker, grade, World
from mini.bridge import solve
from solver import clip
from roll_points import candidates, SOURCES, SUBMIT

os.umask(0o077)
B=ROOT/'rollout-20261222'
ITEMS={r['task']:r for r in read(ROOT/'data/tasks.json') if r['role']=='target'}
G=threading.Semaphore(2)
def require(v,why):
    if not v:raise ValueError(why)
def verified_grade(item,patch,d):
    with G:
        for attempt in range(2):
            r=grade(item,patch,d/('grade-'+uuid.uuid4().hex))
            require((r['task'],r['commit'],r['patch_sha256'])==(item['task'],item['commit'],sha(patch.encode())), 'grade identity')
            if r['status']=='graded' and type(r['score'])==int and r['score'] in (0,1):return r
        raise RuntimeError('official unavailable '+str(r.get('reason')))
def prefix_rows(point):
    p=ROOT/point['source']
    require(p.resolve()==p and p.parent.parent.name==point['task'] and p.parent.parent.parent.relative_to(ROOT).as_posix() in SOURCES,'source mismatch')
    rows=[];digest=hashlib.sha256()
    with p.open('rb') as f:
        for raw in f:
            e=json.loads(raw)
            rows.append(e);digest.update(raw)
            if e['type']=='tool' and e['index']==point['cut']:break
    require(digest.hexdigest()==point['prefix_sha256'] and rows[-1]['index']==point['cut'],'prefix changed')
    return rows

def normalized(output):
    # Keep numbers in failures, test names, comparison results and source code.
    x=re.sub(r'(?<!\w)(?:\d+[:.])*\d+\.\d+\s*(?:seconds?|s)\b','<time>',output)
    x=re.sub(r'0x[0-9a-f]{8,16}\b','<address>',x)
    x=re.sub(r'\b\d{2}:\d{2}:\d{2}(?:\.\d+)?\b','<clock>',x)
    x=re.sub(r'(/tmp/(?:tmp|pytest-))[\w.-]+',r'\1<id>',x)
    x=re.sub(r'(?<=\s)[0-9a-f]{12}(?=\s)','<host>',x)
    x=re.sub(r'(?m)^(random seed:\s*)\d+$',r'\1<seed>',x)
    x=re.sub(r'PYTHONHASHSEED=\d+', 'PYTHONHASHSEED=<seed>',x)
    return x

def reconstruct(item,point,rows):
    """Validate every historical model input. Use the original receipts to construct the exact archived context."""
    queries={e['index']:e for e in rows if e['type']=='model'}
    tools=iter(e for e in rows if e['type']=='tool')
    def ask(history,i):
        q=queries[i]
        require(sha(serial(clip(history)))==q['input_sha'],'history mismatch at '+str(i))
        return q['response']
    def act(command):
        r=next(tools)
        require(command==r['command'] and not SUBMIT.search(command),'action mismatch')
        return dict(output=r['output'],returncode=r['returncode'])
    outcome=solve(item['goal'],'',ask,act,point['cut']+1)
    require(outcome['status']=='LimitsExceeded' and next(tools,None) is None,'not a live prefix')
    # DefaultAgent writes an empty user message on artificial LimitsExceeded.
    msgs=outcome['messages'][:-1]
    require(len(msgs)==2+2*(point['cut']+1) and msgs[-1]['role']=='user','bad history')
    return msgs

class Sandbox(World):
    def patch(self):
        # The stock implementation keeps temporary indices in /tmp. Never put them in the seed.
        cmd="""set -euo pipefail
export GIT_INDEX_FILE=/dev/shm/index-$2
trap 'rm -f -- "$GIT_INDEX_FILE"' EXIT
git read-tree "$1"
git add -A -- .
git diff --cached --full-index --binary --no-ext-diff --no-textconv --no-renames "$1" -- . | head -c 8388609
"""
        buf=self._exec([*BASH,cmd,'patch',self.item['commit'],uuid.uuid4().hex],timeout=100).stdout
        require(len(buf)<=8388608,'patch size')
        return buf.decode()
    def identity(self):
        return sha(self._exec([*BASH,'set -e; git rev-parse HEAD; git ls-files -s -z; git status --porcelain=v1 -z']).stdout)
    def gettmp(self):
        size=int(self._exec(['du','-sb','/tmp']).stdout.split()[0])
        require(size<96*1024*1024,'oversize scratch')
        # Only the sandbox reads and extracts tar entries. Host treats the bytes as opaque.
        return self._exec(['tar','--sort=name','--format=gnu','-C','/tmp','-cf','-','.']).stdout
    def verify(self,seed):
        require(sha(self.patch().encode())==seed['patch'] and self.identity()==seed['git'],'workspace mismatch')
        require(sha(self.gettmp())==seed['tmp'],'scratch mismatch')

class Fork(Sandbox):
    def __init__(self,item,seed,pdir):
        super().__init__(item,'rollout/'+seed['id'])
        self.seed=seed
        self.pdir=pdir
    def __enter__(self):
        image=self.seed['image']
        require(re.fullmatch('sha256:[a-f0-9]{64}',image),'seed image ID')
        self.cid=docker(['run','-d',*FLAGS,'--name',self.name,'--label','rollout.branch='+self.label,
                         '--entrypoint','/bin/sleep',image,'14400']).stdout.decode().strip()
        try:
            require(re.fullmatch('[a-f0-9]{64}',self.cid),'container id')
            data=(self.pdir/'tmp.tar').read_bytes()
            require(sha(data)==self.seed['tmp'],'archive changed')
            docker(['exec','-i',self.cid,'/bin/tar','-C','/tmp','-xpf','-'],input=data)
            self.verify(self.seed)
            return self
        except BaseException:
            self.close();raise

def prepare(point):
    item=ITEMS[point['task']]
    pid=point['prefix_sha256'][:16]
    d=B/'points'/pid
    d.mkdir(parents=True,exist_ok=True)
    if (d/'ready.json').exists():
        state=read(d/'ready.json')
        require(all(state[k]==point[k] for k in ('task','source','cut','tools','prefix_sha256')),'point drift')
        return {**state,**point}
    rows=prefix_rows(point)
    msgs=reconstruct(item,point,rows)
    prefix=[];equivalence=[]
    with Sandbox(item,'replay/'+pid) as w:
        require(not w.patch(),'dirty base')
        for e in rows:
            if e['type']!='tool': continue
            actual=w.step(e['command'],120)
            require(actual['returncode']==e['returncode'] and e['returncode'] not in (124,137),'exit code changed at '+str(e['index']))
            old,new=e['output'],actual['output']
            eq='exact' if old==new else 'normalized' if normalized(old)==normalized(new) else 'different'
            if eq=='different':
                save(d/'mismatch.json',dict(index=e['index'],old=old,new=new))
                raise ValueError('receipt drift at '+str(e['index']))
            equivalence.append(eq)
            patch=w.patch()
            # Delta sees only the same visible excerpts available in the archived mini messages.
            receipt=msgs[3+2*e['index']]['content']
            prefix.append(dict(command=e['command'],result=dict(returncode=e['returncode'],output=old if old in receipt else receipt+'\n[truncated]'),
                               scopeAfter='sha256:'+sha(patch.encode()),index=e['index'],observed=sha(new.encode())))
        require(len(prefix)==point['tools'] and len(prefix)>=5,'tool count')
        payload=dict(prefix=prefix,history=msgs)
        save(d/'prefix.json',payload)
        (d/'base.diff').write_bytes(patch.encode())
        if patch:
            if not (d/'prior.json').exists():save(d/'prior.json',verified_grade(item,patch,d/'prior'))
            before=read(d/'prior.json')
            require(before['patch_sha256']==sha(patch.encode()) and before['score']==0,'already solved before fork')
        tmp=w.gettmp()
        (d/'tmp.tar').write_bytes(tmp)
        state=dict(**point,id=pid,tmp=sha(tmp),git=w.identity(),patch=sha(patch.encode()),prefix_hash=sha(serial(payload)),
                   history_hash=sha(serial(msgs)),base_image=item['image_id'],commit=item['commit'],receipts=Counter(equivalence),
                   pre_score=0 if patch else None,at=now())
        # No credentials, host mounts, test harness or history files enter this network-free container.
        meta=json.loads(docker(['inspect','--format','{{json .Mounts}}',w.cid]).stdout)
        require(all(m['Type']=='tmpfs' for m in meta),'unexpected mount')
        state['image']=docker(['commit','--pause=true','--change','LABEL rollout.prefix='+pid,w.cid],timeout=160).stdout.decode().strip()
        save(d/'checkpoint.json',state)
    with Fork(item,state,d):pass
    save(d/'ready.json',state)
    return state

def main():
    B.mkdir(exist_ok=True)
    lock=(B/'prepare.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not (B/'design.json').exists(),'cohort frozen')
    points=candidates(ROOT)[:30]
    require(0<len(points)<=30 and len({p['prefix_sha256'] for p in points})==len(points),'invalid cohort')
    selection=dict(candidates=points,code={k:sha((ROOT/k).read_bytes()) for k in ['roll_points.py','roll_seal.py']})
    if not (B/'selection-v2.json').exists():save(B/'selection-v2.json',selection)
    require(selection==read(B/'selection-v2.json'),'selection drift')
    def handle(p):
        try:
            out=prepare(p)
            rec=dict(task=p['task'],id=out['id'],accepted=True,kind=p['kind'],receipts=out['receipts'])
        except Exception as e:
            rec=dict(task=p['task'],id=p['prefix_sha256'][:16],accepted=False,error=str(e)[:230],kind=p['kind'])
        log(B/'preparation.jsonl',dict(at=now(),**rec))
        print(now(),json.dumps(rec,ensure_ascii=False),flush=True)
        return rec
    with futures.ThreadPoolExecutor(5) as pool:results=list(pool.map(handle,points))
    save(B/'prepared-v2.json',dict(at=now(),selection=sha(serial(selection)),results=results))
    print('verified',sum(r['accepted']for r in results),len(points),flush=True)
if __name__=='__main__':main()
