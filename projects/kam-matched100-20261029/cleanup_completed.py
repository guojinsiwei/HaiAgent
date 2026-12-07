"""Remove only old, completed, archived Web trial containers. Never force removal."""
from pathlib import Path
import hashlib,json,math,shutil,subprocess,sys,time
P=Path('/data/share/lizh639');OLD=P/'suz-planner-evidence100-20261028';A=P/'kam-mechanism-audit-20261029-141926'
def read(p):return json.loads(p.read_text())
def inspect(ids):
    return json.loads(subprocess.check_output(['docker','inspect',*ids],text=True)) if ids else []
def live(pid,ticks):
    try:
        v=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split();return v[0] not in ['Z','X'] and int(v[19])==ticks
    except OSError:return False
state=read(OLD/'queue-state.json')
assert not any(r.get('stage')=='running' and live(r['pid'],r.get('start_ticks')) for r in state['rows'].values()),'Old queue still active'
ids=subprocess.check_output(['docker','ps','-aq','--filter','label=owner=lizh639','--filter','label=experiment='+OLD.name],text=True).split()
containers={c['Name'].lstrip('/'):c for c in inspect(ids)}
candidates=[];skipped=[]
for d in sorted((OLD/'environments/webarena_verified/runs/suz').iterdir()):
    try:
        result=read(d/'result.json');dep=read(d/'deployment.json')
        assert dep['stage']=='completed' and isinstance(result['official_score'],(int,float))
        assert not result.get('error') and not result.get('grading_error')
        label='__'.join(d.relative_to(OLD).parts);manifest=read(OLD/'archives'/(label+'.manifest.json'))
        archive=OLD/'archives'/(label+'.tar.gz');assert archive.exists()
        assert hashlib.sha256(archive.read_bytes()).hexdigest()==manifest['archive_sha256']
        recorded={r['path']:r for r in manifest['files']}
        for name in ['result.json','official-eval.json','network.har','agent_response.json','execution.json','container.log']:
            assert name in recorded and hashlib.sha256((d/name).read_bytes()).hexdigest()==recorded[name]['sha256'],name
        names=[dep['worker']]+[x['name'] for x in dep['site_containers']]
        for name in names:
            c=containers.get(name)
            if c is None:continue
            assert c['State']['Status']=='exited' and not c['State']['Running']
            assert c['Config']['Labels']['owner']=='lizh639' and c['Config']['Labels']['experiment']==OLD.name
            candidates.append({'id':c['Id'],'name':name,'task':d.name,'image':c['Image'],'archive':str(archive),'archive_sha256':manifest['archive_sha256']})
    except (AssertionError,KeyError,OSError,ValueError) as e:skipped.append({'task':d.name,'reason':str(e)[:120]})
plan={'created':time.time(),'old_queue':str(OLD),'candidates':candidates,'skipped':skipped,'preserve':'all source, images, mounted files, archives, task logs and budgets'}
(A/'cleanup-plan.json').write_text(json.dumps(plan,indent=2))
print(json.dumps({'candidates':len(candidates),'tasks':len({c['task'] for c in candidates}),'skipped':skipped,'apply':'--apply' in sys.argv}),flush=True)
if '--apply' in sys.argv:
    before=shutil.disk_usage(P).free;removed=[];errors=[]
    for c in candidates:
        current=inspect([c['id']])[0]
        assert current['State']['Status']=='exited' and not current['State']['Running']
        assert current['Config']['Labels']['owner']=='lizh639' and current['Config']['Labels']['experiment']==OLD.name
        # No -f and no -v: refuse live containers, retain mounted volumes.
        done=subprocess.run(['docker','container','rm',c['id']],text=True,capture_output=True)
        if done.returncode==0:removed.append(c)
        else:errors.append({'id':c['id'],'error':done.stderr[:300]})
        (A/'cleanup-receipt.json').write_text(json.dumps({'before_free_bytes':before,'after_free_bytes':shutil.disk_usage(P).free,'removed':removed,'errors':errors,'updated':time.time()},indent=2))
    print(json.dumps({'removed':len(removed),'errors':errors,'free_gib_before':before/2**30,'free_gib_after':shutil.disk_usage(P).free/2**30}),flush=True)
