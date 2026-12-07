from pathlib import Path
import json,hashlib,collections,tarfile
CASES=json.loads(Path('/tmp/hld-loss-pairs-20261022.json').read_text())['cases']
OUT=Path('/tmp/hld-loss-audit-20261022');OUT.mkdir(exist_ok=True)
def read(p):
 try:return json.loads(p.read_text())
 except (FileNotFoundError,ValueError):return {}
def clip(x,n=1800):
 s=x if isinstance(x,str) else json.dumps(x,ensure_ascii=False)
 return s if len(s)<=n else s[:n*2//3]+'\n...[clipped]...\n'+s[-n//3:]
index=[]
for i,c in enumerate(CASES):
 tag=f'{i+1:02d}-'+c['task'].replace('instance_','')[:65];entry=dict(benchmark=c['benchmark'],task=c['task'],folder=tag,arms={})
 for arm in ['hld','recuris']:
  spec=c[arm];live=Path(spec['live']);dest=OUT/tag/arm;dest.mkdir(parents=True,exist_ok=True)
  info=dict(live=str(live),score=spec['score'],mechanism=spec,files={})
  for n in ['shared-state.json','agent-exit.json','budget-stop.json','wall-limit.json','provider-state.json','limit-stop.json']:
   if (live/n).exists():info[n]=read(live/n)
  if c['benchmark'].startswith('TB'):grade=live.parent.parent/'verifier';result=read(live.parent.parent/'result.json');info['exception']=result.get('exception_info');info['times']={k:result.get(k) for k in ['started_at','finished_at','agent_execution','verifier']}
  else:grade=live.parent/'grade'
  for p in grade.rglob('*'):
   if not p.is_file():continue
   if p.suffix in ['.json','.txt','.log'] and p.stat().st_size<3000000:
    target=dest/'grade'/p.relative_to(grade);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    info['files'][str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
  if (live.parent/'model.patch').exists():(dest/'model.patch').write_bytes((live.parent/'model.patch').read_bytes())
  transcript=[];commands=[]
  for line_no,line in enumerate((live/'dsh.jsonl').read_text().splitlines(),1):
   try:d=json.loads(line)
   except ValueError:continue
   typ=d.get('type')
   if typ not in ['tool_call','tool_result','text','final','error']:continue
   transcript.append('LINE '+str(line_no)+' '+json.dumps(d,ensure_ascii=False))
   if typ=='tool_call':commands.append(f'LINE {line_no} CALL {d.get("tool")} '+clip(d.get('input'),2200))
   elif typ=='tool_result':commands.append(f'LINE {line_no} RESULT '+clip(d.get('result'),1200))
   elif typ in ['text','final','error']:commands.append(f'LINE {line_no} {typ.upper()} '+clip(d.get('text',d.get('content',d)),1400))
  (dest/'transcript.txt').write_text('\n'.join(transcript));(dest/'compact.txt').write_text('\n\n'.join(commands))
  info['files'][str(live/'dsh.jsonl')]=hashlib.sha256((live/'dsh.jsonl').read_bytes()).hexdigest()
  if arm=='hld':
   states=sorted((live/'kz').glob('*.json'),key=lambda p:p.stat().st_mtime)
   s=read(states[-1]).get('full',{}) if states else {}
   (dest/'public-task.txt').write_text(s.get('taskGoal',''))
   info['final_state']={k:s.get(k) for k in ['memory','monitor','critic','completion','semanticPlanner','delivery','structured','cost','subgoals']}
   events=[]
   for file in (live/'kz').glob('*.jsonl'):
    for line_no,l in enumerate(file.read_text().splitlines(),1):
     try:e=json.loads(l)
     except ValueError:continue
     if e.get('event') in ['semantic_route_selected','semantic_route_switched','semantic_plan_failed','monitor_review','advisor_response','critic_unavailable','critic_protocol_error','critic_review','completion_review','completion_recovery_queued']:
      events.append(dict(file=str(file),line=line_no,**e))
   (dest/'mechanisms.json').write_text(json.dumps(events,indent=2,ensure_ascii=False))
  (dest/'info.json').write_text(json.dumps(info,indent=2,ensure_ascii=False));entry['arms'][arm]=dict(live=str(live),score=spec['score'],cost=info.get('shared-state.json'),exit=info.get('agent-exit.json'))
 index.append(entry)
(OUT/'index.json').write_text(json.dumps(index,indent=2))
with tarfile.open('/tmp/hld-loss-audit-20261022.tar.gz','w:gz') as t:t.add(OUT,arcname='evidence')
print(json.dumps(dict(cases=len(CASES),archive_bytes=Path('/tmp/hld-loss-audit-20261022.tar.gz').stat().st_size)))
