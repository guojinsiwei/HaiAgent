import hashlib,json,pathlib,shutil,time
P=pathlib.Path('/data/share/lizh639');M=P/'gui-methods-3x80-20261026/opencua-r1';N=P/'suz-v04-android30-20261027'
backup=P/'gui-deadline600-20261027/repair-applied-20261027';paths=set();records=[]
for arm in ['vlaa_gui','asm','agent_s1_fixed']:
 paths.add((M/'environments/osworld'/arm/'SUZ/python/run_osworld.py').resolve())
for source in paths:
 assert source.is_relative_to(P);code=source.read_text();target=source.parent/'deadline_guard.py'
 if 'guarded_evaluate' not in code:
  prior=backup/'grading-original'/source.relative_to(P);prior.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,prior)
  code=code.replace('from .observation import fresh_observation','from .observation import fresh_observation\nfrom .deadline_guard import evaluate as guarded_evaluate')
  code=code.replace('env.evaluate()','guarded_evaluate(env,300)')
  code=code.replace("        outcome['phase']='grading'", "        outcome['phase']='grading'\n        outcome.update(wall_seconds=time.time()-started,total_accounted_cny=agent.client.spent,model_requests=len(agent.client.calls))\n        checkpoint=directory/'result.checkpoint.tmp';checkpoint.write_text(json.dumps(outcome,indent=2),encoding='utf-8');checkpoint.replace(directory/'result.json')")
  compile(code,str(source),'exec');source.write_text(code)
 shutil.copy2(N/'deadline_guard.py',target)
 records.append(dict(path=str(source),deadline_seconds=300,durable_before_grading=True,sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
# Clipper permission handling stays outside Solver and never writes clipboard content.
for arm in ['vlaa_gui','asm','agent_s1_fixed']:
 harness=M/'environments/androidworld'/arm/'harness';controller=harness/'android_controller.py'
 if not controller.exists():continue
 code=controller.read_text()
 if 'suz_clipper_guard' not in code:
  prior=backup/'clipper-original'/arm/'android_controller.py';prior.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(controller,prior)
  # Install a read-only foreground/permission recovery around the official getter.
  code=code.replace('    from android_world.env import adb_utils,representation_utils',
   '    from android_world.env import adb_utils,representation_utils\n    from clipper_guard import install as suz_clipper_guard\n    suz_clipper_guard()')
  compile(code,str(controller),'exec');controller.write_text(code)
 shutil.copy2(N/'clipper_guard.py',harness/'clipper_guard.py')
 records.append(dict(path=str(controller),clipper_read_recovery=True))
release=M/'release-lock.json';lock=json.loads(release.read_text());changed=0
for relative,old in lock['files'].items():
 file=M/relative
 if any(file.resolve()==p for p in paths) or any(str(file)==r['path'] for r in records):
  lock['files'][relative]=hashlib.sha256(file.read_bytes()).hexdigest();changed+=1
release.write_text(json.dumps(lock,indent=2))
(backup/'grading-clipper-applied.json').write_text(json.dumps(dict(time=time.time(),applied=records,updated_release_entries=changed,
 existing_agent_processes_not_restarted=True,model_calls=0),indent=2));print(json.dumps(dict(applied=records,updated_release_entries=changed)))
