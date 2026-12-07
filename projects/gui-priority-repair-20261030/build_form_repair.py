from pathlib import Path
import hashlib,json,shutil,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030'
read=lambda p:json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert read(D/'form-official-tests.json')['passed']
roots=[]
for kind,old,new in [('YZ',P/'yz-priority-repair-20261030',P/'yz-form-repair-20261030'),
 ('baselines',P/'methods-priority-repair-20261030/opencua-r1',P/'methods-form-repair-20261030/opencua-r1'),
 ('bare',P/'bare-priority-repair-20261030',P/'bare-form-repair-20261030')]:
 assert not new.exists()
 def ignore(path,names):
  skip={'runs','preflights','preflight','archives','logs','__pycache__','history','validation','snapshots'}
  if Path(path)==old:skip.update({'accounting','control','secrets'})
  return [n for n in names if n in skip or n.endswith('.log')]
 shutil.copytree(old,new,symlinks=True,ignore=ignore)
 campaign=new.parent if kind=='baselines' else new;oldcampaign=old.parent if kind=='baselines' else old
 for name in ['accounting','secrets']:(campaign/name).symlink_to((oldcampaign/name).resolve(),target_is_directory=True)
 if kind=='baselines':(campaign/'.venv').symlink_to((oldcampaign/'.venv').resolve(),target_is_directory=True)
 else:(new/'control').symlink_to((old/'control').resolve(),target_is_directory=True)
 for name in ['logs','history','validation']:(new/name).mkdir(exist_ok=True)
 for file in new.rglob('*'):
  if not file.is_file() or file.is_symlink() or file.suffix not in ['.py','.json','.mjs']:continue
  if set(file.relative_to(new).parts)&{'SUZ','adapters','opencua_base','infra','fixed-memory'}:continue
  if any(x.is_symlink() for x in file.parents if x!=new):continue
  text=file.read_text().replace(str(old),str(new))
  if kind=='baselines':text=text.replace(str(oldcampaign),str(campaign))
  file.write_text(text)
 for link in (new/'environments').glob('**/SUZ'):
  if link.is_symlink():link.unlink();link.symlink_to(new/('opencua_base' if kind=='baselines' else 'SUZ'),target_is_directory=True)
 if kind=='baselines':shutil.copyfile(oldcampaign/'webarena-verified-full.json',campaign/'webarena-verified-full.json')
 webroots=list((new/'environments/webarena_verified').iterdir()) if kind=='baselines' else [new/'environments/webarena_verified']
 for root in webroots:
  if not (root/'launch.py').exists():continue
  shutil.copyfile(D/'browser_evidence.py',root/'harness/browser_evidence.py')
  f=root/'launch.py';text=f.read_text();marker="        write(out/'agent-input.json',inputs)"
  assert marker in text
  text=text.replace(marker,marker+"\n        # Evaluator-only target identity; expected field values are never exported.\n        form_ids=sorted({e['expected']['post_data']['form_id'] for e in task.get('eval',[]) if 'dummy_bin' in str(e.get('expected',{}).get('url','')) and e.get('expected',{}).get('post_data',{}).get('form_id')})\n        write(out/'evidence-config.json',dict(evaluation_only=True,form_ids=form_ids))")
  f.write_text(text);compile(text,str(f),'exec')
 for package in (['adapters','opencua_base','infra','fixed-memory'] if kind=='baselines' else ['SUZ']):
  for f in (new/package).rglob('*'):
   if f.is_file() and '__pycache__' not in f.parts:
    assert sha(f)==sha(old/f.relative_to(new)),str(f)
 lock=read(new/'release-lock.json');lock['files']={n:sha(new/n) for n in lock['files']};save(new/'release-lock.json',lock)
 # This change affects only evaluation after the last agent action. The actual
 # boot/login/action preflight is inherited; the changed collector is tested in
 # real Chromium with three visible forms and official positive/negative grades.
 parent_gate=read(old/'gates/webarena_verified.json');gate={**parent_gate,'release_sha256':sha(new/'release-lock.json'),
  'parent_release':str(old),'parent_gate_sha256':sha(old/'gates/webarena_verified.json'),'physical_environment_unchanged':True,
  'capture_regression':str(D/'form-official-tests.json'),'capture_source_sha256':sha(D/'browser_evidence.py'),'time':time.time()}
 if kind=='baselines':
  actual=Path(parent_gate['receipt']);link=new/'validation/parent-web-preflight';link.symlink_to(actual,target_is_directory=True);gate['receipt']=str(link)
 save(new/'gates/webarena_verified.json',gate)
 save(new/'form-repair-provenance.json',dict(parent=str(old),only_evaluator_target_id_exported=True,expected_values_never_exported=True,
  screenshot_agent_input_unchanged=True,physical_preflight_inherited=parent_gate,real_capture_tests=read(D/'form-official-tests.json')))
 roots.append(dict(kind=kind,root=str(new),campaign=str(campaign)))
save(D/'form-repair-build.json',dict(passed=True,releases=roots,model_calls=0,time=time.time()))
print(json.dumps(roots))
