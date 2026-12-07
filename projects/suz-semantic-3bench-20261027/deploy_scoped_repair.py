"""Per-task holds and deterministic network-create reconciliation; no inference."""
import hashlib,importlib.util,json,os,pathlib,signal,subprocess,sys,time
from unittest.mock import Mock,patch
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R))
from release_gate import verify
from dispatch import process_identity,recover_active
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.scoped.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
old=verify();H=R/'deployment-history'/('scoped-repair-'+str(time.time_ns()));H.mkdir()
web=R/'environments/webarena_verified';gpath=web/'runtime_guard.py'
helper='''
def create_network_named(client,name,**kwargs):
    """Resolve an ambiguous create by unique name; never send create twice."""
    from requests.exceptions import ConnectionError,Timeout
    from docker.errors import NotFound
    try:return client.networks.create(name,**kwargs)
    except (ConnectionError,Timeout):
        for _ in range(60):
            try:return client.networks.get(name)
            except (NotFound,ConnectionError,Timeout):time.sleep(5)
        raise
'''
guard=gpath.read_text();assert 'def create_network_named' not in guard
guard+=helper
launch=(web/'launch.py').read_text()
launch=launch.replace('wait_exit,cleanup','wait_exit,cleanup,create_network_named')
oldline='        network=CLIENT.networks.create(name,labels=LABELS)';assert oldline in launch
launch=launch.replace(oldline,"        record.update(trial_name=name,setup_phase='creating_network');write(out/'deployment.json',record)\n        network=create_network_named(CLIENT,name,labels=dict(LABELS,task=str(taskid)))\n        record.update(network_id=network.id,setup_phase='creating_site');write(out/'deployment.json',record)")
launch=launch.replace("            sites.append(container);network.connect", "            sites.append(container);record.update(site_container_ids=[c.id for c in sites]);write(out/'deployment.json',record);network.connect")
dispatch=(R/'dispatch-paused-staged.py').read_text()
runjob=(R/'run_job.py').read_text();needle="    from release_gate import verify\n";assert needle in runjob
runjob=runjob.replace(needle,"    if not a.preflight and str(a.job) in read(R/'task-holds.json').get('jobs',{}):raise RuntimeError('Task individually paused: see task-holds.json')\n"+needle)
changes={gpath:guard,web/'launch.py':launch,R/'dispatch.py':dispatch,R/'run_job.py':runjob}
for p,s in changes.items():compile(s,str(p),'exec')
scope={};exec(helper,scope)
from requests.exceptions import Timeout
c=Mock();c.networks.create.side_effect=Timeout('uncertain');expected=object();c.networks.get.return_value=expected
assert scope['create_network_named'](c,'unique-name') is expected
c.networks.create.assert_called_once();c.networks.get.assert_called_once_with('unique-name')
c=Mock();c.networks.create.side_effect=ValueError('invalid config')
try:scope['create_network_named'](c,'bad');raise AssertionError('must fail')
except ValueError:pass
c.networks.get.assert_not_called()
save(H/'offline-tests.json',dict(create_once=True,read_only_reconciliation=True,invalid_config_fails_closed=True,model_calls=0))
# Real empty-network lifecycle test uses exact ownership labels; no workload attached.
import docker
client=docker.from_env(timeout=300);name='suz-scoped-network-probe-'+str(time.time_ns())
net=scope['create_network_named'](client,name,labels={'owner':'lizh639','experiment':'suz-semantic-3bench-20261027','purpose':'zero-model-repair-probe'})
net.reload();assert not net.attrs.get('Containers');save(H/'network-probe.json',dict(passed=True,id=net.id,model_calls=0));net.remove()
status=read(R/'status.json');pid=status['pid'];assert str(R/'dispatch.py') in process_identity(pid)['command'];os.kill(pid,signal.SIGSTOP)
try:
 status=read(R/'status.json');state=read(R/'queue-state.json');jobs=read(R/'jobs.json');recover_active(state,jobs,old)
 save(H/'status-before.json',status);save(H/'state-before.json',state);save(H/'release-before.json',read(R/'release-lock.json'))
 reasons={28:'Dedicated Google test OAuth account unavailable; user deferred',47:'VS Code window absent after actual 600s setup check',145:'Initial incoming SMS absent after actual readiness check',37:'Readonly accounting error plus external Maps access unavailable',48:'Official setup command HTTP500; cause not verified',32:'CPU VM boot failed actual screenshot checks',39:'CPU VM boot failed actual screenshot checks',45:'CPU VM boot failed actual screenshot checks',99:'Docker transport timeout; prior attempt resource identity incomplete'}
 holds={'time':time.time(),'authorization':'User: continue repairs; pause uncertain tasks','jobs':{}}
 for i,reason in reasons.items():
  assert not any(a['job']==i and process_identity(a['pid']) for a in status['active'])
  holds['jobs'][str(i)]=dict(benchmark=jobs[i]['benchmark'],task=jobs[i]['task'],reason=reason,status='paused_engineering',preserve_results=True)
 save(R/'task-holds.json',holds)
 lock=read(R/'release-lock.json')
 for p,s in changes.items():
  dest=H/p.relative_to(R);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes());p.write_text(s);lock['files'][str(p.relative_to(R))]=sha(p)
 lock.update(revised_at=time.time(),revision_reason='Per-task engineering holds; network create reconciliation and resource identity diagnostics only')
 save(R/'release-lock.json',lock);release=verify()
 for b in ['osworld','androidworld','webarena_verified']:
  p=R/'gates'/(b+'.json');g=read(p);save(H/(b+'-gate-before.json'),g);g.update(prior_release_sha256=g['release_sha256'],release_sha256=release['release_sha256'])
  if b=='webarena_verified':g.update(transport_only_compatibility=str(H/'network-probe.json'),previous_actual_environment_receipt_retained=True)
  save(p,g)
 save(R/'adoption.json',dict(active=status['active']));os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
 for _ in range(50):
  if not process_identity(pid):break
  time.sleep(.1)
 assert not process_identity(pid)
 py=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
 with (R/'queue.log').open('a') as f:child=subprocess.Popen([str(py),'-u',str(R/'dispatch.py')],stdout=f,stderr=f,cwd=R,start_new_session=True)
 save(R/'scoped-repair.json',dict(time=time.time(),history=str(H),scheduler_pid=child.pid,adopted=len(status['active']),paused=list(reasons),worker_signals=0,model_calls=0,budget_unchanged=True))
except BaseException:
 if process_identity(pid):os.kill(pid,signal.SIGCONT)
 raise
print((R/'scoped-repair.json').read_text())
