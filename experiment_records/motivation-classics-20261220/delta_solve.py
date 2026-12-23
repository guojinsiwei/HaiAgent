"""Delta-on-mini with unmodified mini loop, frozen Delta controller and metered role calls."""
import json,os,subprocess as sp,time,traceback,shutil
from contextlib import contextmanager
import wire
from env_swe import World
from mini.bridge import solve
from solver import clip, POLICY,STEPS
from wire import ROOT,read,save,log,Fault,Budget,redact,now,sha,serial

def _default(*args,**kwargs):
    from bank import Metered
    return Metered(*args,**kwargs)

@contextmanager
def _bridge(directory):
    node=shutil.which(os.environ.get('DELTA_NODE','node'))
    if not node:raise Fault('Delta Node executable unavailable')
    with (directory/'driver.stderr').open('xb') as err:
        env={k:os.environ[k] for k in ('PATH','SYSTEMROOT','WINDIR','TEMP','TMP','LANG') if k in os.environ}
        proc=sp.Popen([node,str(ROOT/'delta_driver.mjs')],stdin=sp.PIPE,stdout=sp.PIPE,stderr=err,
                      cwd=ROOT,env=env)
        try:yield proc
        finally:
            proc.stdin.close()
            try:proc.wait(timeout=3)
            except sp.TimeoutExpired:proc.kill();proc.wait()
            proc.stdout.close()

def run(item,arm,mem,folder,plan,*,client_cls=_default,world_cls=World):
    assert arm=='delta' and mem=='' and item['role']=='target'
    t=item['task']
    assert t in plan['tasks'] and plan['policy']==POLICY
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    if (folder/'solved.json').exists():return read(folder/'solved.json')
    record=dict(experiment=wire.EXP,task=t,arm=arm,pid=os.getpid(),started=now(),image=item['image_id'],
        commit=item['commit'],memory_sha=sha(b''),goal_sha=sha(item['goal'].encode()),policy=POLICY,plan=plan['id'],
        adapter='Delta-on-mini',controller={p:sha((ROOT/p).read_bytes()) for p in ['delta_driver.mjs','delta_solve.py']})
    with (folder/'started.json').open('xb') as f:f.write(serial(record))
    calls=0;tools=0;turns=0;roles={};messages=[];active=None
    events=folder/'events.jsonl'
    print(now(),'start delta',t,folder.name,flush=True)
    try:
        with _bridge(folder) as proc,world_cls(item,wire.EXP+'/delta/'+t) as world:
            deadline=time.monotonic()+POLICY['wall_after_admission']
            client=client_cls(folder,arm,t,plan['config'],deadline,cap=POLICY['cap_CNY'])
            save(folder/'ready.json',dict(world=world.name,ready=now(),duration=7200))
            def ask(msg,role,step):
                nonlocal calls
                if time.monotonic()>=deadline:raise Budget('2h runtime exhausted')
                reply=client.ask(msg,.3,step,role=role,limit=4096)
                calls+=1;roles[role]=roles.get(role,0)+1
                log(events,dict(type='model',time=now(),index=step,role=role,ordinal=calls,temperature=.3,
                                  input_sha=sha(serial(msg)),response=reply,active_route=active))
                return reply
            def rpc(op,step,**data):
                nonlocal active
                payload=dict(op=op,**data)
                while True:
                    proc.stdin.write(serial(payload)+b'\n');proc.stdin.flush()
                    line=proc.stdout.readline()
                    if not line:raise Fault('Delta driver closed; see driver.stderr')
                    reply=json.loads(line)
                    if reply['kind']=='ask':
                        prompt=[dict(role='system',content=reply['system']),
                                dict(role='user',content=serial(reply['payload']).decode())]
                        payload=dict(reply=ask(prompt,reply['role'],step))
                        continue
                    if reply['kind']!='result':raise Fault('unexpected bridge response')
                    active=reply['active']
                    log(events,dict(type='controller',time=now(),op=op,index=step,phase=reply['phase'],active_route=active,
                                    events=reply['events']))
                    return reply
            def query(history,index):
                nonlocal messages,turns
                messages=history
                ctx=rpc('turn',index,messages=clip(history))['messages']
                reply=ask(ctx,'solver',index)
                turns=index+1
                return reply
            def execute(command):
                nonlocal tools
                index=turns-1
                patch=world.patch()[:12000] if 'COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT' in command else None
                rep=rpc('before',index,command=command,patch=patch)
                if 'denied' in rep:
                    log(events,dict(type='refusal',time=now(),index=index,command=command,reason=rep['denied']))
                    return dict(returncode=1,output='Not executed. '+rep['denied'])
                if not rep.get('allowed'):raise Fault('ambiguous dispatch')
                if time.monotonic()>=deadline:raise Budget('2h runtime exhausted')
                result=world.step(command,timeout=min(120,max(1,int(deadline-time.monotonic()))))
                tools+=1
                log(events,dict(type='tool',time=now(),ordinal=tools,index=index,command=command,active_route=active,**result))
                scope='sha256:'+sha(world.patch().encode())
                rpc('observe',index,result=result,scope=scope)
                return result
            rpc('init',0,goal=item['goal'],scope='sha256:'+sha(world.patch().encode()))
            try:
                out=solve(item['goal'],mem,query,execute,STEPS)
                messages=out['messages'];status=out['status'];submission=out['patch'] if status=='Submitted' else ''
            except Budget as e:
                status=str(e);submission=''
            patch=world.patch()
            save(folder/'transcript.json',messages)
            (folder/'candidate.diff').write_bytes(patch.encode())
            if status=='Submitted':(folder/'submission.diff').write_bytes(submission.encode())
            record.update(finished=now(),status=status,turns=turns,tools=tools,model_calls=calls,roles=roles,
                seconds=7200-(deadline-time.monotonic()),cost_estimate=client.spent,patch_bytes=len(submission.encode()),
                patch_sha=sha(submission.encode()),working_patch_sha=sha(patch.encode()),working_patch_bytes=len(patch.encode()))
        save(folder/'solved.json',record)
        print(now(),'solved delta',t,status,roles,tools,flush=True)
        return record
    except Exception as e:
        save(folder/'failed.json',dict(at=now(),error=redact(e),kind=type(e).__name__,calls=calls,actions=tools,
            trace=traceback.format_exc()[-900:]))
        print(now(),'interrupted delta',t,redact(e),flush=True)
        raise

