import collections,json,os,pathlib,time
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
audit=read(D/'drain-20261027/audit.json');reasons=collections.Counter();examples=[]
for row in audit['issues']:
 folder=pathlib.Path(row['path'])
 p=folder/'asm-schema-errors.jsonl'
 if p.exists():
  for line in p.read_text().splitlines():
   event=json.loads(line);reasons[event.get('error','unknown')]+=1
  if len(examples)<3:
   for file in sorted((folder/'model-io').glob('*.response.txt')):
    request=read(file.with_name(file.stem+'.request.json'))
    if not request.get('role','').startswith('asm/memory-update'):continue
    raw=file.read_text()
    try:json.loads(raw.strip().removeprefix('```json').removesuffix('```').strip())
    except json.JSONDecodeError as exc:
     examples.append(dict(index=row['index'],error=str(exc),near_error=raw[max(0,exc.pos-85):exc.pos+85]));break
status=read(D/'status.json');boot=int(next(l.split()[1] for l in pathlib.Path('/proc/stat').read_text().splitlines() if l.startswith('btime ')))
active=[]
for entry in status.get('active',[]):
 proc=pathlib.Path('/proc')/str(entry['pid'])
 if not proc.exists():continue
 j=read(D/'jobs.json')[entry['job']];R=P/('suz-semantic-3bench-20261027' if j['method']=='suz' else 'gui-methods-3x80-20261026/opencua-r1')
 root=R/'environments'/j['benchmark']
 if j['method']!='suz':root=root/j['method']
 out=root/('runs/androidworld' if j['benchmark']=='androidworld' else 'runs')/j['method']/j['task']
 activity=[]
 for name in ['agent.jsonl','cost-ledger.jsonl','method-events.jsonl','worker-status.json']:
  f=out/name
  if f.exists():activity.append(f.stat().st_mtime)
 cfg=read(out/'run-config.json');worker=read(out/'worker-status.json')
 active.append(dict(**entry,age_seconds=round(time.time()-boot-entry['start_ticks']/os.sysconf('SC_CLK_TCK')),
  last_activity_age=round(time.time()-max(activity)) if activity else None,worker_stage=worker.get('stage'),
  output_config={k:cfg.get(k) for k in ['initial_output_tokens','max_output_tokens','truncation_recovery_tokens','bounded_response_recovery','output_recovery_reasoning_effort','max_seconds']}))
record=dict(time=time.time(),schema_errors=dict(reasons),malformed_examples=examples,active=active,
 stop_exists=(D/'STOP').exists(),started_now=len(read(D/'queue-state.json').get('started',[])),started_at_pause=read(D/'drain-20261027/pause.json')['started_count'])
(D/'drain-20261027/fault-details.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
print(json.dumps(dict(schema_errors=dict(reasons),malformed_examples=examples,active=len(active),oldest=sorted(active,key=lambda x:-x['age_seconds'])[:4],
 started_now=record['started_now'],started_at_pause=record['started_at_pause'],stop_exists=record['stop_exists']),ensure_ascii=False))
