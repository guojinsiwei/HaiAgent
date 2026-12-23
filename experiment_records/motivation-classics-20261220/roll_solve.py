"""Three continuations use a single mini loop, identical frozen prefix, and workspace-patch grading."""
import contextlib, json, os, subprocess, time
from collections import Counter
import math, re, random

def choose(responses,seed):
    choices={}
    for j,s in enumerate(responses):
        blocks=re.findall(r'```bash\n(.*?)\n```',s,re.DOTALL)
        if len(blocks)==1 and blocks[0].strip():
            choices.setdefault(blocks[0].strip(),j)
    rng=random.Random(seed)
    index=rng.choice(list(choices.values())) if choices else 0
    return index,dict(unique=len(choices),distinct_indices=list(choices.values()),
                      index_selected=index,entropy_bits=math.log2(len(choices)) if choices else None)
from wire import ROOT, save, read, sha, serial, now, log, Fault, Budget
from mini.bridge import solve
from solver import clip
from roll_seal import Fork, require, ITEMS

@contextlib.contextmanager
def driver(d):
    with (d/'controller.stderr').open('xb') as stderr:
        proc=subprocess.Popen([os.environ['DELTA_NODE'],str(ROOT/'roll_delta.mjs')],cwd=ROOT,
                 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=stderr,env={'PATH':os.environ['PATH'],'LANG':'C.UTF-8'})
        try:yield proc
        finally:
            proc.stdin.close()
            try:proc.wait(timeout=4)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
            proc.stdout.close()

def run_one(d,pdir,seed,arm,rep,plan,mem,client_cls,world_cls=Fork):
    task=seed['task']; item=ITEMS[task]
    data=read(pdir/'prefix.json')
    require(seed['prefix_hash']==sha(serial(data)),'corrupt prefix')
    history=data['history']
    require(sha(serial(history))==seed['history_hash'] and history[-1]['role']=='user','not a decision boundary')
    require(arm in plan['arms'] and (arm=='rb')==bool(mem),'condition drift')
    if mem:require(sha(mem.encode())==plan['memory'][task]['sha'],'memory changed')
    d.mkdir(parents=True,exist_ok=False)
    record=dict(plan=plan['id'],point=seed['id'],task=task,arm=arm,repeat=rep,history=seed['history_hash'],
                memory=sha(mem.encode()),image=seed['image'],tmp=seed['tmp'],git=seed['git'],base_patch=seed['patch'],started=now())
    save(d/'started.json',record)
    roles=Counter(); tools=turns=0; events=d/'events.jsonl'
    prefix=data['prefix']
    with world_cls(item,seed,pdir) as world, (driver(d) if arm=='delta' else contextlib.nullcontext()) as proc:
        start=time.monotonic()
        deadline=start+plan['seconds']
        c=client_cls(d,arm,task,plan['cfg'],deadline,cap=plan['cap'])
        save(d/'ready.json',dict(**record,verified=now(),sandbox=world.name))
        def ask(msg,role,i):
            if time.monotonic()>=deadline:raise Budget('time')
            temp=plan['temperature'][arm] if role=='solver' else .3
            count=plan['samples'] if arm=='high' and role=='solver' else 1
            responses=[]
            for j in range(count):
                responses.append(c.ask(msg,temp,i,role=role,limit=plan['max_tokens']))
                roles[role]+=1
            if count>1:
                seed_key=sha(serial([plan['rng'],seed['id'],rep,i]))
                index,info=choose(responses,seed_key)
                log(events,dict(type='draw',index=i,seed=seed_key,proposals=responses,**info))
                response=responses[index]
            else:response=responses[0]
            log(events,dict(type='model',time=now(),index=i,role=role,temperature=temp,input_sha=sha(serial(msg)),response=response))
            return response
        def rpc(op,i,**kw):
            payload=dict(op=op,**kw)
            while True:
                proc.stdin.write(serial(payload)+b'\n');proc.stdin.flush()
                line=proc.stdout.readline()
                if not line: raise Fault('Delta bridge stopped')
                reply=json.loads(line)
                if reply['kind']=='result':
                    log(events,dict(type='controller',time=now(),index=i,op=op,phase=reply['phase'],active_route=reply['active'],events=reply['events']))
                    return reply
                require(reply['kind']=='ask','driver protocol')
                req=[dict(role='system',content=reply['system']),dict(role='user',content=serial(reply['payload']).decode())]
                payload=dict(reply=ask(req,reply['role'],i))
        # The mini agent receives exactly the archived conversation after its initial messages.
        # No pre-fork command reaches execute(). RB only appends memory to the common system prompt.
        def query(msgs,i):
            nonlocal turns
            require(msgs[1]==history[1] and (msgs[0]==history[0] if not mem else msgs[0]['content'].endswith(mem)), 'task prompt mismatch')
            full=[*msgs[:2],*history[2:],*msgs[2:]]
            if i==0:
                require(full[1:]==history[1:], 'continuation mismatch')
                log(events,dict(type='fork',index=0,prefix_sha=sha(serial(full[1:])),effective_history=sha(serial(full)),at=now()))
            ctx=clip(full)
            if proc:ctx=rpc('turn',i,messages=ctx)['messages']
            turns=i+1
            return ask(ctx,'solver',i)
        def execute(command):
            nonlocal tools
            i=turns-1
            submit='COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT' in command or 'MINI_SWE_AGENT_FINAL_OUTPUT' in command
            if proc:
                rep=rpc('before',i,command=command,patch=world.patch()[:12000] if submit else None)
                if 'denied' in rep:
                    log(events,dict(type='refusal',time=now(),index=i,command=command,reason=rep['denied']))
                    return dict(returncode=1,output='Not executed. '+rep['denied'])
                require(rep.get('allowed'),'dispatch failed')
            if time.monotonic()>=deadline:raise Budget('time')
            res=world.step(command,timeout=min(120,max(1,int(deadline-time.monotonic()))))
            tools+=1
            patch=world.patch()
            scope='sha256:'+sha(patch.encode())
            log(events,dict(type='tool',index=i,ordinal=tools,time=now(),command=command,scope=scope,**res))
            if proc:rpc('observe',i,result=res,scope=scope)
            if not res['returncode'] and submit:
                # Never let a protocol typo force a retry loop. Keep actual output for audit.
                lines=res['output'].splitlines()
                if any(s.strip() in ('COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT','MINI_SWE_AGENT_FINAL_OUTPUT') for s in lines):
                    log(events,dict(type='finish',index=i,working_patch=scope,marker_first=bool(lines and lines[0].strip() in ('COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT','MINI_SWE_AGENT_FINAL_OUTPUT'))))
                    return dict(output='COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT\n'+patch,returncode=0)
            return res
        if proc:
            rpc('init',0,goal=item['goal'],scope='sha256:'+sha(b''),prefix=prefix)
        try:
            out=solve(item['goal'],mem,query,execute,plan['turns'])
            status=out['status']
        except Budget as e:
            if str(e) not in ('budget exhausted','2h runtime exhausted','time'):raise
            status='LimitsExceeded'
        require(status in ('Submitted','LimitsExceeded'),'invalid termination')
        patch=world.patch()
        (d/'workspace.diff').write_bytes(patch.encode())
        record.update(status=status,turns=turns,tools=tools,seconds=time.monotonic()-start,
                      cost_estimate=c.spent,roles=roles,finished=now(),patch_sha=sha(patch.encode()),
                      changed=sha(patch.encode())!=seed['patch'],patch_bytes=len(patch.encode()))
    save(d/'solved.json',record)
    return record
