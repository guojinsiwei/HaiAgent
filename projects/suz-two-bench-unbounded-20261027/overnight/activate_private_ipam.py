"""After independent validation, opt only new Web workers into private IPAM."""
import fcntl,hashlib,json,os,pathlib,signal,subprocess,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';C=P/'private-network-ipam-r7-20261028';DEADLINE=1793140140
def read(path):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return {}
def main():
 record=Q/'control/private-ipam-activation.json'
 if read(record).get('completed'):return
 while time.time()<DEADLINE and not read(C/'validated.json').get('passed'):
  if read(C/'validation-status.json').get('passed') is False and (C/'validation-status.json').exists() and not pathlib.Path('/proc',str(read(C/'validation-process.json').get('pid'))).exists():raise RuntimeError('Network validation failed; no activation')
  time.sleep(3)
 assert read(C/'validated.json').get('passed') and time.time()<DEADLINE
 python=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
 # Confirm all host interpreters load the opt-in before any paid task starts.
 env=dict(os.environ,PYTHONPATH=str(C),SUZ_PRIVATE_IPAM='1',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
 interpreters=[python,P/'gui-methods-3x80-20261026/.venv/bin/python',P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python']
 for interpreter in interpreters:
  trial=subprocess.run([str(interpreter),'-c',"from docker.models.networks import NetworkCollection;assert NetworkCollection._suz_private_ipam;print('opt-in-ok')"],env=env,capture_output=True,text=True)
  assert trial.returncode==0,'Host interpreter adapter did not initialize'
 source=Q/'dispatch_two_bench_maintenance.py';target=Q/'dispatch_two_bench_ipam_r7.py';text=source.read_text()
 marker=" return [str(py),'-u',str(root/'run_job.py'),'--job',str(j['source_job'])],root,env"
 assert marker in text
 patch=" if j['benchmark']=='webarena_verified':\n  env['PYTHONPATH']="+repr(str(C))+"+os.pathsep+env.get('PYTHONPATH','')\n  env['SUZ_PRIVATE_IPAM']='1'\n"
 text=text.replace(marker,patch+marker)
 text=text.replace('from repair_admission import effective_release,apply_validated_plan',"from repair_admission import effective_release,apply_validated_plan\nimport sys\nsys.path.insert(0,"+repr(str(C))+")\nfrom ipam_admission import admit_failures")
 text=text.replace('  foreign=foreign_android();active=',"  admit_failures(Q,jobs,state,out)\n  foreign=foreign_android();active=")
 text=text.replace('execution_release=str(cwd))','execution_release=str(cwd),engineering_overlay=(\'private-ipam-r7\' if j[\'benchmark\']==\'webarena_verified\' else None))')
 assert 'admit_failures(Q,jobs,state,out)' in text;compile(text,str(target),'exec');target.write_text(text)
 old=read(Q/'dispatch-process.json');pid=old['pid'];actual=pathlib.Path(old.get('script',str(source)))
 assert str(actual).encode() in pathlib.Path('/proc',str(pid),'cmdline').read_bytes(),'Scheduler identity mismatch'
 assert not (Q/'STOP').exists();pause='temporary private network adapter activation';(Q/'STOP').write_text(pause);time.sleep(20)
 state=read(Q/'queue-state.json');alive={k:r['pid'] for k,r in state['rows'].items() if r['stage']=='running'}
 os.kill(pid,signal.SIGTERM);lock=(Q/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX);fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
 with (Q/'dispatch-ipam-r7.log').open('ab') as log:proc=subprocess.Popen([str(python),'-u',str(target)],cwd=Q,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 (Q/'dispatch-process.json').write_text(json.dumps(dict(pid=proc.pid,script=str(target),time=time.time(),parallel=32,active_jobs_preserved=len(alive),network_overlay='private-ipam-r7'),indent=2))
 assert (Q/'STOP').read_text()==pause;(Q/'STOP').unlink();time.sleep(2);assert proc.poll() is None
 receipt=dict(completed=True,time=time.time(),scheduler_pid=proc.pid,previous_scheduler=pid,active_children_before=len(alive),active_children_still_present=sum(pathlib.Path('/proc',str(p)).exists() for p in alive.values()),parallel=32,model_calls=0,original_budgets_unchanged=True,agent_source_unchanged=True,overlay=str(C),dispatcher_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
 record.write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':main()
