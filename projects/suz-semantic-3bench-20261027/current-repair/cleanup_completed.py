import pathlib,json,time,docker,shutil,importlib.util
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027';H=pathlib.Path(json.loads((D/'latest-storage-mechanism-audit.json').read_text())['history']);c=docker.from_env(timeout=90);inventory=json.loads((D/'storage-inventory-latest.json').read_text());spec=importlib.util.spec_from_file_location('queue',D/'dispatch.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);jobs=m.read(D/'jobs.json');protected={str(m.output(jobs[a['job']]).resolve()) for a in m.read(D/'status.json')['active']};removed=[];skipped=[];reclaimed=0
before=shutil.disk_usage('/data/docker').free
candidates=[]
for row in inventory['candidates']:
 if row.get('out') and (row['out'] in protected or time.time()-pathlib.Path(row['out'],'result.json').stat().st_mtime<600):continue
 candidates.append(row)
for row in reversed(candidates):
 if len(removed)>=40 or reclaimed>=20*1024**3:break
 try:
  obj=c.containers.get(row['id']);obj.reload();a=obj.attrs;labels=a['Config'].get('Labels') or {};assert labels.get('owner')=='lizh639';assert labels.get('experiment') in ['suz-semantic-3bench-20261027','gui-methods-opencua-r1','gui-repair-zero-model'];assert a['State']['Status'] in ['exited','dead','created']
  if row.get('out'):
   out=pathlib.Path(row['out']);result=json.loads((out/'result.json').read_text());assert isinstance(result.get('official_score'),(int,float)) and not result.get('error') and not result.get('grading_error');assert str(out.resolve()) not in {str(m.output(jobs[x['job']]).resolve()) for x in m.read(D/'status.json')['active']}
   logs=out/'container.log'
   if not logs.exists():logs.write_bytes(obj.logs())
  else:
   logs=H/(row['id']+'.log');logs.write_bytes(obj.logs())
  meta=dict(id=obj.id,name=obj.name,image=a['Image'],labels=labels,state=a['State'],mounts=a['Mounts'],result_dir=row.get('out'),logs=str(logs),force=False,remove_volumes=False)
  (H/(obj.id+'.json')).write_text(json.dumps(meta,indent=2));size=c.api._get(c.api._url('/containers/{0}/json',obj.id),params={'size':'1'}).json().get('SizeRw',0) or 0
  obj.reload();assert obj.status in ['exited','dead','created'];obj.remove(force=False,v=False);reclaimed+=size;removed.append(dict(id=obj.id,name=meta['name'],writable_bytes=size,result_dir=row.get('out')))
 except Exception as e:skipped.append(dict(id=row['id'],error=type(e).__name__+': '+str(e)[:200]))
 p=H/'cleanup-progress.json';p.write_text(json.dumps(dict(time=time.time(),removed=removed,skipped=skipped,reclaimed_writable_bytes=reclaimed,done=False),indent=2))
result=dict(time=time.time(),removed=removed,skipped=skipped,reclaimed_writable_bytes=reclaimed,docker_free_before=before,docker_free_after=shutil.disk_usage('/data/docker').free,done=True,images_removed=0,volumes_removed=0,active_workers_signalled=0,historical_results_preserved=True,model_calls=0);(H/'cleanup-progress.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k not in ['removed','skipped']}),flush=True)
