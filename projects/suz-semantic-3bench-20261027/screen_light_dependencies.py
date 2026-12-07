"""Screen only public setup dependencies and cached asset metadata, never outcomes."""
import collections,hashlib,json,os,pathlib,re,signal,sys,time
R=pathlib.Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.screen.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
H=R/'dependency-screen'/str(time.time_ns());H.mkdir(parents=True)
jobs=read(R/'jobs.json');assert len(jobs)==150
policy={'version':1,'scope':'Current frozen 150-task cohort only; no replacement or paid replay',
 'basis':'Public task instruction/setup, existing cache metadata, site readiness; no results, scores or trajectories',
 'max_single_asset_bytes':100*1024**2,'max_task_assets_bytes':200*1024**2,
 'defer_web_sites':['map','gitlab','wikipedia'],
 'defer_os_dependencies':['Live external webpages/search','OAuth/login accounts','Runtime extension installation','Missing/unverified cached assets','Assets above fixed size limits'],
 'retain_local_tasks_regardless_of_difficulty_or_infeasibility':True,
 'normal_inflight_tasks':'Finish under original limits; report outside selected subset if deferred',
 'existing_engineering_holds':'Preserved independently; dependency eligibility does not release them',
 'budget_cny':{'total':1200,'per_task_cumulative':8}}
save(H/'policy.json',policy)
rows=[]
for i,j in enumerate(jobs):
 E=R/'environments'/j['benchmark'];t=read(E/j['path']);reasons=[];evidence={}
 if j['benchmark']=='osworld':
  cfg=t.get('config',[]);urls=[u for a in cfg for u in a.get('parameters',{}).get('urls_to_open',[]) if u.startswith(('https://','http://'))]
  if urls:reasons.append('live_external_webpage');evidence['live_urls']=urls
  if any(a.get('type') in {'googledrive','login'} for a in cfg):reasons.append('external_test_account')
  instruction=t.get('instruction','')
  if re.search(r'search the Internet|Google Maps|Google Scholar|arxivdaily|homepage links|clone the repo',instruction,re.I):reasons.append('live_external_search_or_service')
  commands=[str(a.get('parameters',{}).get('command','')) for a in cfg]
  if any('--install-extension' in c or re.search(r'\b(?:pip|apt-get)\s+install\b',c) for c in commands):reasons.append('runtime_package_or_extension_download')
  manifest=E/'assets'/t['id']/'download-manifest.json'
  if not manifest.exists():reasons.append('cached_asset_manifest_missing');assets=[]
  else:assets=read(manifest)
  sizes=[]
  for a in assets:
   p=(E/a['file']).resolve();assert p.is_relative_to((E/'assets').resolve())
   if not p.exists() or p.stat().st_size!=a['bytes']:reasons.append('cached_asset_missing_or_size_mismatch');continue
   sizes.append(p.stat().st_size)
  evidence.update(apps=t.get('related_apps',[]),asset_count=len(assets),asset_total_bytes=sum(sizes),asset_max_bytes=max(sizes or [0]))
  if max(sizes or [0])>policy['max_single_asset_bytes'] or sum(sizes)>policy['max_task_assets_bytes']:reasons.append('assets_above_fixed_limit')
 elif j['benchmark']=='webarena_verified':
  evidence['sites']=t['sites'];evidence['site_readiness']={site:read(E/'sites'/(site+'.json')).get('stage') for site in t['sites']}
  for site in t['sites']:
   if site in policy['defer_web_sites']:reasons.append('heavy_or_unready_site:'+site)
   elif evidence['site_readiness'][site]!='ready':reasons.append('site_not_ready:'+site)
 elif j['benchmark']=='androidworld':
  evidence={'task_class':t['class'],'assets':'Existing frozen CPU emulator image and official local task fixtures; no new bulk download queued'}
 else:raise AssertionError(j['benchmark'])
 rows.append(dict(job=i,benchmark=j['benchmark'],task=j['task'],task_sha256=hashlib.sha256((E/j['path']).read_bytes()).hexdigest(),dependency_eligible=not reasons,reasons=sorted(set(reasons)),evidence=evidence))
manifest={'created_at':time.time(),'policy_file':str(H/'policy.json'),'tasks':rows,'original_cohort_preserved':True,'model_calls':0}
save(H/'manifest.json',manifest)
# Publish individual holds atomically. Running jobs are deliberately untouched.
p=R/'task-holds.json';holds=read(p);save(H/'task-holds-before.json',holds)
new_holds=[]
for row in rows:
 if row['dependency_eligible']:continue
 k=str(row['job']);reason='Dependency-screen defer: '+', '.join(row['reasons'])
 if k in holds['jobs']:
  holds['jobs'][k]['dependency_screen_reasons']=row['reasons'];continue
 holds['jobs'][k]=dict(benchmark=row['benchmark'],task=row['task'],reason=reason,status='deferred_dependency',preserve_results=True,paused_at=time.time(),screen_manifest=str(H/'manifest.json'));new_holds.append(row['job'])
holds['time']=time.time();save(p,holds)
# Stop only this campaign's own bulk map downloader. Completed archives stay intact.
proc={}
for d in pathlib.Path('/proc').iterdir():
 if not d.name.isdigit():continue
 try:
  fields=(d/'stat').read_text().rsplit(')',1)[1].split();args=[x.decode() for x in (d/'cmdline').read_bytes().split(b'\0') if x]
  proc[int(d.name)]=dict(ppid=int(fields[1]),args=args,start_ticks=int(fields[19]))
 except (OSError,UnicodeError):continue
roots=[pid for pid,d in proc.items() if str(R/'resume_map_assets.py') in d['args']]
stopped=[]
for root in roots:
 tree={root}
 while True:
  add={pid for pid,d in proc.items() if d['ppid'] in tree}-tree
  if not add:break
  tree|=add
 # Current helper may own only Python plus curl. Unknown children need inspection.
 assert all(pid==root or pathlib.Path(proc[pid]['args'][0]).name=='curl' for pid in tree),{pid:proc[pid] for pid in tree}
 for pid in tree:
  try:os.kill(pid,signal.SIGSTOP)
  except ProcessLookupError:pass
 save(H/'map-processes-before-stop.json',{str(pid):proc[pid] for pid in tree})
 for pid in sorted(tree,reverse=True):
  try:os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT);stopped.append(pid)
  except ProcessLookupError:pass
mp=R/'map-range-repair.json';mr=read(mp);save(H/'map-repair-before.json',mr)
mr.update(stage='paused_by_user_dependency_screen',paused_at=time.time(),reason='Defer bulk-data tasks; completed archives and routing partial retained',screen_manifest=str(H/'manifest.json'));save(mp,mr)
counts={b:dict(total=sum(r['benchmark']==b for r in rows),selected=sum(r['benchmark']==b and r['dependency_eligible'] for r in rows),deferred=sum(r['benchmark']==b and not r['dependency_eligible'] for r in rows)) for b in ['osworld','webarena_verified','androidworld']}
record=dict(created_at=time.time(),history=str(H),counts=counts,new_holds=new_holds,map_processes_stopped=stopped,model_calls=0,paid_replays=0,original_budget_unchanged=True,original_results_unchanged=True)
save(R/'dependency-screen-latest.json',record);print(json.dumps(record,indent=2))
