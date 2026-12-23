"""Execute an isolated fork. Jobs are immutable; only the first branch buys the common prefix."""
import json,os,importlib,subprocess as sp,tempfile,types,re,traceback,time,hashlib
from pathlib import Path
from adapter import SOURCE, WORKER, prepare_files
from delta2_evo.deployment import launch,gate
from delta2_evo.datasets import host
from delta2_evo.datasets.build import digest,read_manifest
ROOT=Path(__file__).resolve().parent
EMPTY=dict(requests=0,tokens=0,spent=0,seconds=0)
NATIVE=dict(rival='native',solo='native')

def read(p):return json.loads(Path(p).read_bytes())
def lines(p):return [json.loads(x) for x in p.read_bytes().splitlines() if x]
def save(p,x):
    p=Path(p)
    with tempfile.NamedTemporaryFile(dir=p.parent,mode='w',delete=False) as f:
        json.dump(x,f,indent=2); f.flush(); os.fsync(f.fileno())
    os.replace(f.name,p)
def check(ok,msg):
    if not ok:raise ValueError(msg)
def setup():
    check(ROOT==Path.cwd(),'training root')
    launch.install_prebuilt()
    importlib.import_module('delta2_evo.deployment.continue').install_prep()
    import grade_fix
    grade_fix.install()
    import grade_extra
    grade_extra.install()

def make(row,arm,exp,policy,prefix=None):
    p=prefix or EMPTY
    return dict(id=digest([exp,row['id'],arm]),task=row['id'],benchmark=row['benchmark'],
        group=row['group'],split=row['split'],arm=arm,experiment=exp,source=('7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1' if policy.get('workflow',False) is None else SOURCE),
        workerId=WORKER,policy=policy,policyId=digest(policy),prefix_requests=p['requests'],
        prefix_spent=p['spent'],prefix_seconds=p['seconds'],prefix_tokens=p['tokens'])

def invoke(job,spec,audit,parent=None,test_gate=None):
    args=spec['dockerArgs']
    app=job['benchmark']=='appworld'
    check(args.count('--network')==1 and spec['workspace']=={'appworld': '/app', 'tb21': '/app', 'longcli': '/app', 'sweverified': '/testbed', 'swepro': '/app'}[job['benchmark']],'workspace')
    network=args[args.index('--network')+1]
    if app:
        check(re.fullmatch('delta2-[a-f0-9]{20}',network) and
              host.docker('network','inspect','--format','{{.Internal}}',network).strip()==b'true','network')
    else: check(network=='none','network')
    check((parent is not None)==(job['arm']=='child'),'prefix arm')
    if test_gate is None:
        check(not (ROOT/'HOLD').exists() and (ROOT/'campaign.json').is_file(),'paid entry held')
        check(0<=job['prefix_seconds']<7200 and job['prefix_requests']<400 and job['prefix_spent']<50000000,'budget')
    with tempfile.TemporaryDirectory(prefix='.worker-',dir=ROOT) as dn:
        tmp=Path(dn)
        overrides=prepare_files(job,tmp)
        def bind_selected(src,dst,read_only=True):
            mounts=host.bind(overrides.get(src,src),dst,read_only)
            if dst=='/run/evo' and parent is not None:
                mounts+=host.bind(parent/'tape.json','/opt/prefix/tape.json')
            return mounts
        original=launch.solve
        run=types.FunctionType(original.__code__,dict(original.__globals__,bind=bind_selected,
                gate=test_gate or launch.gate),original.__name__,original.__defaults__)
        run.__kwdefaults__=original.__kwdefaults__
        run(job=job,spec=spec,directory=audit,evo_policy=tmp/'policy.json',offline=False)
    sp.run([str(ROOT/'assets/node/bin/node'),str(ROOT/('native-check.mjs' if job['source']=='7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1' else 'pair-check.mjs')),str(audit),
             job['experiment'],job['task'],job['arm'],job['source']],check=True,timeout=90)
    return True

def prefix_info(audit):
    tape=read(audit/'tape.json')
    n=tape['logical_count']
    events=lines(audit/'provider-events.jsonl')
    req=[e for e in events if e['event']=='request' and e['logical_request']<=n]
    paid={e['lease']:e for e in events if e['event']=='settlement_accepted'}
    check(set(r['logical_request'] for r in req)==set(range(1,n+1)) and
        all(r['lease'] in paid and r['role']==tape['tape'][r['logical_request']-1]['role'] for r in req),'prefix accounting')
    tokens=sum(paid[r['lease']]['tokens'] for r in req)
    spent=3*tokens+12*sum(paid[r['lease']]['usage']['output_tokens'] for r in req)
    leases={e['lease'] for e in req}
    waits=lines(audit/'admission.jsonl') if (audit/'admission.jsonl').exists() else []
    excluded=sum(e['wait_s'] for e in waits if e['lease'] in leases)
    return dict(tokens=tokens,spent=spent,requests=len(req),seconds=max(0,tape['elapsed_ms']/1000-excluded),
                state=tape['state']['decision_state'],sha=tape['prefix_sha256'],state_sha=tape['state_sha256'])

def solve(row,arm,exp,policy,root,prefix=None):
    folder=root/arm
    job=make(row,arm,exp,policy,prefix)
    if (folder/'result.json').is_file():
        check(read(folder/'job.json')==job,'changed job')
        return read(folder/'result.json')
    folder.mkdir()
    save(folder/'job.json',job)
    audit=folder/'audit';audit.mkdir()
    def run(spec):
        check(spec['image']==row['image_id'],'unexpected image id')
        return invoke(job,spec,audit,root/'parent/audit' if prefix else None)
    print('BEGIN',row['id'],arm,policy,flush=True)
    env=host.evaluate(job,audit,folder/'scratch',run,manifest=ROOT/'all.json',**launch.META)
    t=read(audit/'pair-transport.json')
    score=read(audit/'official.json')
    check(score['id']==row['id'] and score['score'] in (0,1),'missing official score')
    check(t['ok'] and t['requests']+job['prefix_requests']<=400 and not t.get('unsettled'),'incomplete ledger')
    check(read(audit/'pair-identity.json')['policyId']==job['policyId'],'policy drift')
    if prefix:
        proof=read(audit/'prefix-proof.json')
        check(proof['verified'] and proof['prefix_sha256']==prefix['sha'] and
              proof['state_sha256']==prefix['state_sha'],'proof mismatch')
    result=dict(score=int(score['score']),physical=t['tokens'],tokens=t['tokens']+job['prefix_tokens'],
                requests=t['requests'],versions=t['versions'],environment=env,policy=policy)
    save(folder/'result.json',result)
    print('SCORE',row['id'],arm,result['score'],result['tokens'],flush=True)
    return result

def attempt(row,exp,parent,child,root):
    if (root/'outcome.json').exists():return read(root/'outcome.json')
    root.mkdir(exist_ok=True)
    result=dict(task=row['id'],group=row['group'],domain=row['benchmark'],split=row['split'],experiment=exp)
    try:
        a=result['parent']=solve(row,'parent',exp,parent,root)
        audit=root/'parent/audit'
        if not (audit/'tape.json').exists():
            result.update(status='ineligible',reason=read(audit/'prefix-skip.json')['reason']
                          if (audit/'prefix-skip.json').exists() else 'no_accepted_first_plan')
        else:
            prefix=result['prefix']=prefix_info(audit)
            state=result['state']=prefix['state']
            if parent[state]==child[state]:
                check(row['split']=='validation','identical training policies')
                result.update(status='unchanged')
            else:
                b=result['child']=solve(row,'child',exp,child,root,prefix)
                check(a['environment']==b['environment'],'environment mismatch')
                result.update(status='matched')
    except Exception as e:
        (root/'failure.log').write_text(traceback.format_exc())
        result.update(status='error',reason=type(e).__name__)
    save(root/'outcome.json',result)
    print('PAIR',row['id'],result['status'],result.get('reason',''),flush=True)
    return result
