import json,os,sys,time,signal,subprocess,shutil
from pathlib import Path
R=Path(sys.argv[1]).resolve();HOST=sys.argv[2];S=R/'maintenance/fragment-release-v4'
def read(p):return json.loads(p.read_text())
def write(p,x):
 t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(x,indent=2));t.replace(p)
def process(pid):
 try:
  p=Path('/proc')/str(pid);st=(p/'stat').read_text().split(') ',1)[1].split()
  return st[0],st[19],(p/'cmdline').read_bytes().split(b'\0')[:-1]
 except FileNotFoundError:return None
def live(pid):
 p=process(pid);return p and p[0] not in ('Z','X')
d=R/'arms/full';paused=False;oldpid=None
try:
 while True:
  c=read(d/'coordinator.json');oldpid=c['pid'];pr=process(oldpid)
  if not live(oldpid):
   write(S/'handover.json',dict(status='old_already_finished_no_restart',pid=oldpid));sys.exit(0)
  workers=[]
  for f in d.rglob('worker.json'):
   w=read(f)
   if w.get('coordinator_pid')==oldpid and live(w['pid']):workers.append((f.parent,w['pid']))
  if not workers and pr[0]=='T' and (S/'handover.json').exists():
   prior=read(S/'handover.json')
   if prior.get('old_pid')==oldpid and prior.get('status')=='draining_current_episodes':
    workers=[(Path(v['case']),v['pid']) for v in prior['workers']]
  if workers:break
  write(S/'handover.json',dict(status='waiting_for_current_learning_call',pid=oldpid));time.sleep(3)
 args=[a.decode() for a in pr[2]];entry=Path(args[args.index('-u')+1]);source=entry.read_text()
 os.kill(oldpid,signal.SIGSTOP);paused=True
 write(S/'handover.json',dict(status='draining_current_episodes',old_pid=oldpid,
   workers=[dict(case=str(p),pid=pid) for p,pid in workers],scores_retained=True))
 deadline=time.time()+2400
 while any(live(pid) for _,pid in workers):
  if time.time()>deadline:raise TimeoutError('current episode not finished; retain old coordinator')
  if (R/'USER-STOP.json').exists():raise RuntimeError('user_stop')
  time.sleep(3)
 os.kill(oldpid,signal.SIGTERM);os.kill(oldpid,signal.SIGCONT);paused=False
 for _ in range(40):
  if not live(oldpid):break
  time.sleep(.2)
 assert not live(oldpid),'coordinator still active'
 registry=d/'train/registry/registry.json';before=read(registry)
 write(S/'registry-before.json',before);after=json.loads(json.dumps(before))
 for candidate in after['candidates'].values():
  if candidate['status']=='published':continue
  if candidate.get('evaluation_progress'):
   candidate.setdefault('legacy_episode_evaluations',[]).append(candidate.pop('evaluation_progress'))
  if candidate['status'] in ('proposed','inconclusive','stopped','stale_parent'):
   candidate['status']='proposed'
 after['history'].append(dict(event='publication_process_migrated',at=time.time(),grades_invalidated=False,
   source_sha256=read(S/'source-lock.json')['source_sha256']))
 assert before['versions']==after['versions'] and before['active_version_id']==after['active_version_id']
 write(registry,after)
 # Adapt external entry only; all Agent source lives in the new immutable runtime.
 for a,b in [("read(root/'settings.json')","read(Path("+repr(str(S/'settings.json'))+"))"),
             ("root/'prepared'","Path("+repr(str(S/'prepared'))+")")]:
  source=source.replace(a,b)
 source=source.replace('    from additive.evolution import Registry','    from additive.fragments import FragmentEvaluator as EpisodeEvaluator\n    from additive.evolution import Registry')
 assert 'FragmentEvaluator as EpisodeEvaluator' in source
 source=source.replace("    tasks=plan['tasks'];evaluator=None",
   '    sys.path.insert(0,'+repr(str(S))+')\n    from fragment_resume import install\n    run_training_stream,run_heldout=install(root,args.arm,run_training_stream,run_heldout)\n'+"    tasks=plan['tasks'];evaluator=None")
 source=source.replace("directory/'independent-cold-v3'","directory/'fragment-release-v4'").replace("directory/'zh-v3'","directory/'fragment-release-v4'")
 # Current entry may contain an older resume helper; the final fragment_resume binding wins.
 compile(source,str(S/'entry.py'),'exec');(S/'entry.py').write_text(source)
 env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
 if HOST=='school':
  python='/data/share/lizh639/jz-live-validation-20261104/cua-lite-integration-20261107/env/bin/python'
  prefix=[python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python]
 else:
  python='/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python';prefix=[python]
  env.update(read(Path('/mnt/lizh639/jz-webarena-lite-20261107/environment.json')))
 env['PYTHONPATH']=os.pathsep.join(read(S/'settings.json')['pythonpath'])
 with (S/'resume.log').open('xb') as log:
  child=subprocess.Popen(prefix+['-u',str(S/'entry.py'),'arm','--root',str(R),'--arm','full','--resume'],
      env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 launch=read(R/'launch.json');launch.setdefault('workers',{})['full']=child.pid
 launch.setdefault('worker_entry',{})['full']=str(S/'entry.py')
 launch.setdefault('worker_sources',{})['full']=read(S/'source-lock.json')['source_sha256']
 launch.setdefault('worker_runtime',{})['full']=str(S/'runtime')
 write(R/'launch.json',launch)
 write(S/'handover.json',dict(status='switched_after_current_episodes',old_pid=oldpid,pid=child.pid,
   source_sha256=read(S/'source-lock.json')['source_sha256'],all_grades_preserved=True,
   versions_retained=len(after['versions']),publication_only_change=True,at=time.time()))
except BaseException as e:
 if paused and live(oldpid):os.kill(oldpid,signal.SIGCONT)
 write(S/'handover-error.json',dict(error=str(e),old_pid=oldpid,old_coordinator_resumed=bool(paused)))
 raise
