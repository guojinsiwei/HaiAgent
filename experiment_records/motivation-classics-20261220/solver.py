"""Same mini-SWE-agent for all arms. Only the temperature schedule and the selected memory can change."""
from wire import *
from mini.bridge import solve
from env_swe import World
import math,traceback
STEPS=250
POLICY={'base':.3,'initial':1.2,'floor':.3,'cool_by':10,'max_turns':STEPS,'wall_after_admission':7200,'max_tokens':4096,'cap_CNY':50}
def temperature(arm,step):
    assert arm in ('source','fixed','ead','rb')
    if arm!='ead' or step>=10:return .3
    return round(max(.3,2.2-math.exp(math.log(1.9)*step/10)),6)
def clip(msgs):
    # Applies to all arms equally. Keep issue, memory and newest complete user message.
    if len(serial(msgs))<285000:return msgs
    kept=[];space=max(20000,246000-len(serial(msgs[:2])))
    for m in reversed(msgs[2:]):
        space-=len(serial(m))
        if space<0:break
        kept.append(m)
    while kept and kept[-1]['role']!='assistant':kept.pop()
    if not kept:raise Budget('no safe context')
    return msgs[:2]+kept[::-1]
def run(item,arm,mem,folder,plan):
    t=item['task'];id_=arm+'/'+t
    folder.mkdir(parents=True,exist_ok=True)
    if (folder/'solved.json').exists():return read(folder/'solved.json')
    if (folder/'started.json').exists():raise Fault('occupied attempt')
    assert (arm=='rb')==bool(mem)
    assert (arm=='source')==(item['role']=='source')
    record=dict(experiment=EXP,task=t,arm=arm,pid=os.getpid(),started=now(),image=item['image_id'],commit=item['commit'],
        memory_sha=sha(mem.encode()),goal_sha=sha(item['goal'].encode()),policy=POLICY,plan=plan['id'])
    save(folder/'started.json',record)
    print(now(),'start',id_,folder.name,flush=True)
    calls=[0];steps=[0];messages=[]
    try:
        with World(item,EXP+'/'+id_) as w:
            deadline=time.monotonic()+7200
            c=Client(folder,arm,t,plan['config'],deadline)
            save(folder/'ready.json',dict(world=w.name,ready=now(),duration=7200))
            def ask(history,index):
                nonlocal messages
                messages=history
                ctx=clip(history)
                answer=c.ask(ctx,temperature(arm,index),index)
                calls[0]=index+1
                log(folder/'events.jsonl',dict(type='model',time=now(),index=index,temperature=temperature(arm,index),input_sha=sha(serial(ctx)),
                        omitted=len(history)-len(ctx),response=answer))
                return answer
            def act(command):
                if time.monotonic()>=deadline:raise Budget('2h runtime exhausted')
                result=w.step(command,timeout=min(120,max(1,int(deadline-time.monotonic()))))
                steps[0]+=1
                log(folder/'events.jsonl',dict(type='tool',time=now(),ordinal=steps[0],index=calls[0]-1,command=command,**result))
                return result
            try:
                outcome=solve(item['goal'],mem,ask,act,STEPS)
                status=outcome['status']
                messages=outcome['messages']
                official_patch=outcome.get('patch','')
            except Budget as e:
                status=str(e);official_patch=''
            patch=w.patch()
            save(folder/'transcript.json',messages)
            (folder/'candidate.diff').write_bytes(patch.encode())
            if status=='Submitted':
                (folder/'submission.diff').write_bytes(official_patch.encode())
            # Submit exactly the diff the agent submitted. A non-submission stays a non-submission.
            record.update(finished=now(),status=status,turns=calls[0],tools=steps[0],seconds=7200-(deadline-time.monotonic()),
                cost_estimate=c.spent,patch_bytes=len(official_patch.encode()),patch_sha=sha(official_patch.encode()),
                working_patch_sha=sha(patch.encode()),working_patch_bytes=len(patch.encode()))
        save(folder/'solved.json',record)
        print(now(),'solved',id_,status,calls[0],steps[0],flush=True)
        return record
    except Exception as e:
        err=dict(at=now(),error=redact(e),kind=type(e).__name__,calls=calls[0],actions=steps[0],trace=traceback.format_exc()[-900:])
        save(folder/'failed.json',err)
        print(now(),'interrupted',id_,type(e).__name__,redact(e),flush=True)
        raise

