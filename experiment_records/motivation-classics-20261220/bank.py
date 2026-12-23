"""Build a fixed ReasoningBank, only from non-target trajectories."""
from initial import *
from induction import SUCCESSFUL_SI,FAILED_SI
BANK=ROOT/'bank'
PAIRS=ROOT/'retrieval/pairs.json'
SEAL=BANK/'frozen.json'
ITEMS={i['task']:i for i in read(ROOT/'data/tasks.json')}
EMPTY=("KeyError: 'content'","Fault: empty model content","Fault: unusable token counters")
class Metered(Client):
    def ask(self,*args,**kwargs):
        for i in range(3):
            try:return super().ask(*args,**kwargs)
            except Fault as e:
                if str(e) not in EMPTY or i==2:raise
                # No environment action happened. Keep all metering for invalid replies.
                time.sleep(2**(i+1))
def singleton(name):
    os.umask(0o077)
    f=(ROOT/(name+'.lock')).open('a')
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    return f
def extract(text):
    parts=re.split(r'(?im)^\s*#\s+Memory Item\s*\d+[:.]?\s*$',text)[1:]
    if not parts and re.search('(?im)^## Title',text):parts=[text]
    parts=[v.strip().strip(chr(96)).strip() for v in parts]
    if not 1<=len(parts)<=3 or any(not all(re.search(r'(?im)^##\s+'+k+r'\b',p) for k in ('Title','Description','Content')) for p in parts):
        raise Fault('memory format')
    return parts
def induce(t,p):
    assert t in p['sources'] and t not in p['tasks']
    d=BANK/t
    if (d/'memory.json').exists():return
    src=solved('source',t)
    msgs=read(src/'transcript.json')
    traj='\n'.join(m['content'] for m in msgs if m['role']!='system')
    task=ITEMS[t]['goal']
    meta=dict(task=t,plan=p['id'],trace_sha=sha(serial(msgs)))
    c=Metered(d,'source',t,p['config'],cap=50-read(src/'solved.json')['cost_estimate'])
    def ask(si,q,T,i,role,limit):
        return c.ask([dict(role='system',content=si),dict(role='user',content=q)],T,i,role,limit)
    if not (d/'decision.json').is_file():
        q=f"Task: {task}\n\nTrajectory:\n{traj}\n\nDid the agent successfully complete the task? Answer with 'success' or 'fail' only."
        v=ask('You are a helpful assistant that judges whether the agent successfully completed the task.',q,0.,0,'source_judge',32)
        if v.lower().strip().strip('. *') not in ('success','fail'):raise Fault('judge format')
        save(d/'decision.json',dict(**meta,success='success' in v.lower()))
    dec=read(d/'decision.json')
    assert dec['trace_sha']==meta['trace_sha']
    v=ask(SUCCESSFUL_SI if dec['success'] else FAILED_SI,f'**Query:** {task}\n\n**Trajectory:**\n{traj}',1.,1,'memory_induction',4096)
    items=extract(v)
    save(d/'memory.json',dict(**meta,items=items,success=dec['success'],cost=c.spent))
    print(now(),'induced',t,len(items),flush=True)
def memories(p):
    pair=read(PAIRS)
    assert sha(PAIRS.read_bytes())=='f79c285a49787ba228a45e9cc2c08e668d1a9372d53055c862ef3a43608c662a'
    assert set(pair)==set(p['tasks']) and set(pair.values())<=set(p['sources'])
    if not all((BANK/t/'memory.json').is_file() for t in p['sources']):return {}
    rows={t:read(BANK/t/'memory.json') for t in p['sources']}
    assert all(r['task']==t and r['plan']==p['id'] and r['items'] for t,r in rows.items())
    rec=dict(plan=p['id'],items={t:sha(serial(r)) for t,r in rows.items()},retrieval=sha(serial(pair)))
    if not SEAL.exists():
        save(SEAL,dict(at=now(),record=rec))
        print(now(),'bank frozen',sum(len(r['items']) for r in rows.values()),flush=True)
    assert read(SEAL)['record']==rec
    return {t:'\n\n'.join(rows[src]['items']) for t,src in pair.items()}

