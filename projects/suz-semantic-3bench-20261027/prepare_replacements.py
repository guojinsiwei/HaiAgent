"""Freeze resource-screened replacements using public tasks and cache metadata only."""
import collections,hashlib,json,pathlib,re,shutil,time
R=pathlib.Path(__file__).resolve().parent;B=R.parent/'opencua-baseline-516-20261026'
SEED='suz-light-dependencies-replacement-20261027-v1'
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
S=R/'replacement-stage';assert not S.exists(),'Keep the frozen replacement stage'
S.mkdir();jobs=read(R/'jobs.json');original={(j['benchmark'],j['task']) for j in jobs}
screen=read(pathlib.Path(read(R/'dependency-screen-latest.json')['history'])/'manifest.json')
holds=read(R/'task-holds.json')['jobs'];kept={b:[] for b in ['osworld','webarena_verified','androidworld']};excluded=[]
for row in screen['tasks']:
 if row['dependency_eligible'] and str(row['job']) not in holds:kept[row['benchmark']].append(row['job'])
 else:excluded.append(dict(job=row['job'],benchmark=row['benchmark'],task=row['task'],dependency_reasons=row['reasons'],engineering_hold=holds.get(str(row['job']))))
assert {b:len(v) for b,v in kept.items()}==dict(osworld=33,webarena_verified=28,androidworld=48)
pool={b:[] for b in kept};audit=[]
cache_roots=[B/'osworld/assets',B/'osworld-repair1/assets',B/'osworld-repair2/assets',B/'osworld-network-repair1/assets']
for b in kept:
 parent=B/b;manifest=read(parent/'task-manifest.json');save(S/'parents'/(b+'.json'),manifest)
 for row in manifest['tasks']:
  tid=str(row['id'])
  if (b,tid) in original:continue
  src=parent/row['path'];t=read(src);reasons=[];cache=None
  if b=='osworld':
   apps=' '.join(t.get('related_apps',[])).lower()
   if any(x in apps for x in ['chrome','thunderbird','vs_code','vscode']):reasons.append('avoid_new_live-browser/mail/VSCode setup')
   if re.search(r'https?://|internet|website|online|google|homepage|arxiv',t.get('instruction',''),re.I):reasons.append('external-service instruction')
   cfg=t.get('config',[])
   if any(a['type'] in ['login','googledrive','chrome_open_tabs'] for a in cfg):reasons.append('account/live-browser setup')
   if any(re.search(r'--install-extension|\b(?:pip|apt-get)\s+install\b',str(a.get('parameters',{}))) for a in cfg):reasons.append('runtime package installation')
   for root in cache_roots:
    m=root/tid/'download-manifest.json'
    if not m.exists():continue
    assets=read(m);valid=True
    for a in assets:
     p=(root.parent/a['file']).resolve()
     if not p.is_relative_to(root.resolve()) or not p.exists() or p.stat().st_size!=a['bytes'] or a['bytes']>100*1024**2:valid=False;break
    if valid and sum(a['bytes'] for a in assets)<=200*1024**2:cache=(root,assets);break
   if cache is None:reasons.append('all fixtures not already available within fixed size cap')
   group=row['domain']
  elif b=='webarena_verified':
   if not t.get('sites') or not set(t['sites'])<={'reddit','shopping','shopping_admin'}:reasons.append('bulk-data/unready site')
   for site in t.get('sites',[]):
    if read(R/'environments/webarena_verified/sites'/(site+'.json')).get('stage')!='ready':reasons.append('site not ready')
   group='+'.join(sorted(t.get('sites',[])))
  else:
   apps=set(t.get('apps',[]))
   allowed={'markor','pro expense','contacts','clock','tasks','files','settings','simple gallery pro'}
   if not apps or not apps<=allowed:reasons.append('prefer fully local supported apps for replacements')
   if t.get('max_steps',0)<20:reasons.append('avoid very short single-action replacements')
   group='+'.join(sorted(apps))
  audit.append(dict(benchmark=b,task=tid,source=str(src),eligible=not reasons,reasons=reasons,stratum=group))
  if not reasons:pool[b].append(dict(id=tid,source=src,task=t,stratum=group,cache=cache))
new=[];selected={b:list(v) for b,v in kept.items()};manifests={}
for b,candidates in pool.items():
 need=50-len(kept[b]);assert len(candidates)>=need,(b,need,len(candidates))
 groups=collections.defaultdict(list)
 for c in candidates:groups[c['stratum']].append(c)
 quotas={g:len(cs)*need//len(candidates) for g,cs in groups.items()};remaining=need-sum(quotas.values())
 order=sorted(groups,key=lambda g:(-(len(groups[g])*need%len(candidates)),hashlib.sha256((SEED+b+g).encode()).hexdigest()))
 for g in order[:remaining]:quotas[g]+=1
 picks=[]
 for g in sorted(groups):picks.extend(sorted(groups[g],key=lambda c:hashlib.sha256((SEED+b+c['id']).encode()).hexdigest())[:quotas[g]])
 assert len(picks)==need
 E=R/'environments'/b;em=read(E/'task-manifest.json');(S/'before'/b).mkdir(parents=True);shutil.copy2(E/'task-manifest.json',S/'before'/b/'task-manifest.json')
 for c in picks:
  rel='tasks/'+('webarena-'+c['id'] if b=='webarena_verified' else c['id'])+'.json';dest=S/'environments'/b/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(c['source'],dest)
  j=dict(benchmark=b,task=c['id'],path=rel,budget_bucket=b+'/suz/'+c['id'],cohort_revision=2);idx=len(jobs)+len(new);new.append(j);selected[b].append(idx)
  er=dict(id=c['id'],path=rel,sha256=sha(dest),stratum=c['stratum'],source=str(c['source']))
  if b=='osworld':er['index']=len(em['tasks'])
  em['tasks'].append(er)
  if c['cache'] is not None:
   root,assets=c['cache'];cache_dest=S/'environments/osworld/assets'/c['id'];cache_dest.mkdir(parents=True)
   for a in assets:
    source=(root.parent/a['file']).resolve();relative=source.relative_to(root/c['id']);target=cache_dest/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    assert sha(target)==a['sha256'],'Cached official fixture hash mismatch'
   save(cache_dest/'download-manifest.json',assets)
  selected_row=dict(job=idx,**er);manifests.setdefault(b,[]).append(selected_row)
 em['replacement_revision']=dict(seed=SEED,new_tasks=need,original_tasks=50,outcomes_consulted=False)
 save(S/'environments'/b/'task-manifest.json',em)
save(S/'jobs.json',jobs+new)
evaluation={'revision':2,'seed':SEED,'selection_basis':'Public dependencies and cached fixture availability; environment fault holds excluded; scores/trajectories never read','target_per_benchmark':50,'selected_jobs':selected,'new_tasks':manifests,'excluded_original_tasks':excluded,'original_jobs_preserved':len(jobs),'historical_job_count':len(jobs)+len(new),'budget_total_cny':1200,'budget_per_task_cny':8}
save(S/'evaluation-cohort-v2.json',evaluation);save(S/'candidate-audit.json',audit)
assert all(len(set(v))==50 for v in selected.values()) and len(new)==41
record=dict(time=time.time(),stage=str(S),kept={b:len(v) for b,v in kept.items()},added={b:len(v) for b,v in manifests.items()},eligible_pool={b:len(v) for b,v in pool.items()},new_jobs=len(new),historical_jobs=len(jobs)+len(new),model_calls=0)
save(R/'replacement-prepared.json',record);print(json.dumps(record,indent=2))
