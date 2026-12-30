"""Read only the historical logs. No shell command, replay, network or grading inside this script."""
from pathlib import Path as P
import hashlib, json, re, sys, gzip, collections
R=lambda p: json.loads(p.read_bytes())
H=lambda x:hashlib.sha256(x).hexdigest()
rank=lambda *x:H(('delta-node-v1/2712/'+'/'.join(map(str,x))).encode())
BASE=P.cwd()
EXACT={'SWE':{},'TB2.1':{},'AppWorld':{}}
roots=set()
for b in sorted(P('.').glob('eager-*/backend-plan.json')):
    plan=R(b)
    for p in plan['points']:
        t=p['task']
        if 'pre_tests' in p:
            assert p['pre_score']==p['origin']['score']==0
            EXACT['SWE'][str(P(p['source']))]=p
        else:
            k={'tb21':'TB2.1','appworld':'AppWorld'}[p['benchmark']]
            assert p['source']['score']==0
            a=P(p['source']['run'])
            assert a.is_absolute() and a.parent.name=='runs' and P('/EXAMPLE_WORKSPACE') in a.resolve().parents
            roots.add(a.parent)
            EXACT[k][str(a/'parent/audit/dsh.jsonl')]=p
assert [len(g)for g in EXACT.values()]==[10,5,5]

def signal(text,bad):
    if re.search(r'\b[1-9]\d* failed\b|^FAILED [^\n]+::|^FAIL: |^ERROR: test_',text,re.M):return 'failed-test'
    if re.search(r'(?m)^(?:E\s+)?(?:[a-zA-Z_][.\w]*\.)?(?:AssertionError|[A-Za-z]+Error|[A-Za-z]*Exception):|Traceback \(most recent call last\)|module is not allowed:',text):return 'exception'
    if bad or re.search(r'\[exit code: [1-9]\d*\]',text):return 'nonzero'
    return ''

def iter_steps(f,bench):
    pending={};k=0;rev=None;submitted=False;prefix=hashlib.sha256()
    for l in f.open('rb'):
        prefix.update(l)
        if not l.strip():continue
        e=json.loads(l)
        if bench=='SWE':
            if e['type']!='tool':continue
            tool='bash';i=int(e['index']);s=str(e.get('output',''));bad=e.get('returncode',0)!=0
            usable=True
        else:
            if e['type']=='tool_call':pending[e['callId']]=e['tool']
            if e['type']!='tool_result':continue
            k+=1;i=k
            tool=pending.pop(e.get('callId'),None)
            if not tool:break
            s=str(e.get('result',''));bad=e.get('status')=='error'
            if tool.startswith('kz_') or tool in ('exit_plan_mode','skill') or re.search(r'"executed"\s*:\s*false',s[:190]):continue
            if bench=='AppWorld':
                for raw in re.findall(r'APPWORLD_AUDIT ([^\n]+)',s):
                    try:world=json.loads(raw)
                    except ValueError:continue
                    rev=world.get('revision',rev)
                    submitted|=bool(world.get('submitted'))
                if submitted:break
            usable=not pending
        # A matched flag is a lead for review, not a failure label.
        what=signal(s,bad) if tool in ('bash','run','shell','terminal') else ('tool-error' if bad else '')
        yield dict(index=i,flag=what,hash=prefix.hexdigest(),ready=usable,revision=rev)

def process(f,bench,t,score,grade,source=None):
    ss=list(iter_steps(f,bench))
    if not ss:return None
    first=source['cut'] if source else None
    if source:
        assert source['task']==t and not score
        if bench=='SWE':assert read_grade_id(grade)==source['origin']['grade_id']
        else:
            raw=f.open('rb')
            with raw:assert H(raw.read(source['source']['prefix_bytes']))==source['source']['prefix_sha256']
    pivot=sum(q['index']<=first for q in ss) if first is not None else None
    record=dict(benchmark=bench,task=t,previous_step=pivot,source=str(f),source_hash=H(f.read_bytes()),
                official_sha=H(grade.read_bytes()),score=score,previous_cut=first,external=len(ss),candidates=[])
    prior=None
    for j,x in enumerate(ss,1):
        if not x['ready']:continue
        if not score:
            if not x['flag']:continue
            # Coalesce only adjacent errors of the same class; preserve all other triggers.
            if prior and prior[0]==j-1 and prior[1]==x['flag']:
                prior=(j,x['flag']);continue
            prior=(j,x['flag'])
            if x['index']==first:continue
        elif j/len(ss)<.2 or j/len(ss)>.8:continue
        state='restore-required'
        if bench=='AppWorld' and x['revision']!=0:state='world-state-unverified'
        record['candidates'].append(dict(index=x['index'],step=j,prefix=x['hash'],signal=x['flag'],revision=x['revision'],
            state=state,rank=rank(bench,t,record['source_hash'],x['index']),relative=('random' if score else 'later' if x['index']>first else 'earlier')))
    if score:record['candidates']=sorted(record['candidates'],key=lambda q:q['rank'])[:1]
    return record
def read_grade_id(f):return R(f)['grade_id']
data=[];counts=collections.Counter()
def add(f,bench,t,score,g):
    source=EXACT[bench].get(str(f))
    if not score and not source:return
    if not f.is_file():counts['missing_log']+=1;return
    x=process(f,bench,t,score,g,source)
    if x:data.append(x)
    else:counts['empty']+=1

for g in sorted(P('runs').glob('*/*/attempt-*/official.json')):
    z=R(g)
    if z['status']=='graded' and z['score'] in (0,1):
        add(g.parent/'events.jsonl','SWE',z['task'],z['score'],g)
for root in sorted(roots):
    for g in sorted(root.glob('*/parent/audit/official.json')):
        z=R(g);tag,_,t=z.get('id','').partition(':')
        if tag not in ('appworld','tb21') or t=='path-tracing':continue
        outcome=g.parents[2]/'outcome.json'
        if not outcome.is_file() or R(outcome).get('score')!=z.get('score'):continue
        if z['score'] in (0,1):
            add(g.parent/'dsh.jsonl',{'appworld':'AppWorld','tb21':'TB2.1'}[tag],t,z['score'],g)
assert sum(x['score']==0 for x in data)==20
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(data=data,excluded=counts)).encode()))
