"""Verify the fixed Planner input and the static part of the first Solver turn.
The first KZ panel depends on the live Planner reply. Bind its active route to
the real event log instead of replaying the offline mock or using its hash.
"""
import hashlib, json, threading
from functools import wraps

lock=threading.Lock()
rows={}
slot=threading.local()
PANEL='Current KZ panel. It supersedes previous KZ panels. Evidence and role claims are fallible.\n'

def require(condition,reason):
    if not condition: raise RuntimeError(reason)

def export():
    with lock: return dict(rows)

class Inputs:
    def get(self,key):
        pair=getattr(slot,'verified',None)
        require(pair and key==pair[0],'unverified input receipt')
        return pair[1]

def mock_plan():
    return json.dumps(dict(task_model=dict(problem='offline check',environment='frozen workspace',unknowns=[]),
        new_routes=[dict(hypothesis='workspace restored',mechanism='inspect public workspace',target='cwd',
            steps=['pwd','check current path'],progress_signal='working folder',abandon_when='wrong path',
            evidence_ids=[],evaluation=dict(suitability=.8,disposition='retain',reason='offline validation',evidence_ids=[]))],
        existing_evaluations={},reason='offline check',evidence_ids=[],memory_use=[]))

def projected(msg,audit,offline,gate):
    seen=[]
    def strip(s):
        if not isinstance(s,str) or PANEL not in s: return s
        start,body=s.split(PANEL,1)
        data,end=json.JSONDecoder().raw_decode(body)
        sem=data['semantic_planner']
        require(data.get('evidence',[])==[] and sem['reconnaissance_required']==0,'unexpected first evidence')
        active=sem.get('active_route')
        rid=active and active['id']
        if not rid:
            require(not offline and sem['phase']=='degraded','missing initial route')
        else:
            require(sem['phase']=='solving' and data['route_action']['route']==rid,'route handoff')
            require(any(json.loads(line).get('selected')==rid for f in (audit/'device/kz').glob('*.jsonl')
                        for line in f.read_bytes().splitlines() if b'semantic_initial_selection' in line),'absent route receipt')
        seen.append(rid)
        return start+PANEL+'<checked-dynamic-panel>'+body[end:]
    out=[]
    for m in msg['messages']:
        c=m['content']
        if m['role']=='user':
            if isinstance(c,str): c=strip(c)
            elif isinstance(c,list): c=[dict(b,text=strip(b['text'])) if 'text' in b else b for b in c]
        out.append(dict(m,content=c))
    require(len(seen)==1,'unexpected dynamic panel count '+str(len(seen)))
    return gate.sha(gate.serial(dict(msg,messages=out))),seen[0]

def install(B,gate,offline,proof):
    original=gate._respond_one
    if not offline and hasattr(gate,'set_inputs'):
        require(not gate._inputs,'unexpected existing static inputs')
        gate._inputs=Inputs()

    @wraps(original)
    def checked(job,audit,mock,state,q):
        require(mock==offline and job['experiment']==gate._plan['id'] and job['arm']=='delta_v4','wrong arm')
        if state['decisions']>0: return original(job,audit,mock,state,q)
        role=q['role']
        pid=job['point']
        msg={k:q[k] for k in ('messages','tools','max_tokens')}
        full=gate.sha(gate.serial(msg))
        if not state['seen']:
            require(role=='semantic_planner','first role '+role)
            identity=gate.read(audit/'device/identity.json')
            require(identity['source']==gate._plan['v4'] and identity['point']==pid and
                    identity['observations']==gate._plan['observations'][pid] and
                    identity['config']['branchSeed']==gate.sha(job['referenceJob'].encode()),'wrong source or observation')
            require(b'prior_observations' in gate.serial(msg) and not msg['tools'],'planner prefix')
            if not offline: require(proof['first'][pid]['planner']==full,'first planner hash drift')
            state['_planner']=full
            ans=original(job,audit,mock,state,q)
            if mock: ans=dict(ans,content=mock_plan())
            return ans
        require(role in gate.SOLVER and '_planner' in state,'unexpected role before first solver '+role)
        receipt=gate.read(audit/'device/initial-input.json')
        require(receipt['goal'] and receipt['transcript']==1 and receipt['memory']==0,'public input drift')
        static,rid=projected(msg,audit,offline,gate)
        row=dict(planner=state['_planner'],solver_static=static)
        if offline:
            with lock:
                require(rows.setdefault(pid,row)==row,'inconsistent first message')
        else:
            require(proof['first'][pid]==row,'first solver envelope drift')
        gate.save(audit/'first-checked.json',dict(row,trial=job['id'],active=rid,solver=full))
        slot.verified=(pid+'/'+job['arm'],full)
        try: return original(job,audit,mock,state,q)
        finally: slot.verified=None
    gate._respond_one=checked

def accounted(job,out,proof):
    audit=out/'audit'
    v=json.loads((audit/'first-checked.json').read_bytes())
    first=(audit/'initial-message.jsonl').read_bytes().splitlines()
    require(len(first)==1 and v['trial']==job['id'] and json.loads(first[0])['sha']==v['solver'] and
            {k:v[k] for k in ('planner','solver_static')}==proof['first'][job['point']],'missing first-input proof')
