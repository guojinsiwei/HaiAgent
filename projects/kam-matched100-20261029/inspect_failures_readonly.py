from pathlib import Path
import json,re,sqlite3
N=Path('/data/share/lizh639/kam-matched100-20261029')
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def lines(p):
    if not p.exists():return []
    out=[]
    for l in p.read_text().splitlines():
        try:out.append(json.loads(l))
        except ValueError:pass
    return out
jobs=read(N/'jobs.json');queue=read(N/'queue-state.json');out=[]
for i,j in enumerate(jobs):
    d=N/'environments'/j['benchmark']/'runs/suz'/j['task'];r=read(d/'result.json')
    if not r or (isinstance(r.get('official_score'),(int,float)) and r['official_score']>=1):continue
    status=str(r.get('agent_status',''));error=r.get('error') or r.get('grading_error')
    if not(error or any(t in status for t in ['token bound','protocol','transport','controller unavailable','controller exited'])):continue
    cfg=read(d/'run-config.json') or read(N/'environments'/j['benchmark']/'model-config.json')
    events=lines(d/'agent.jsonl');cost=lines(d/'cost-ledger.jsonl');mechanisms=lines(d/'mechanisms.jsonl')
    chosen=[e for e in events if e.get('event') in ['role_protocol_rejected','hld_critic_protocol_exit','hld_critic_duplicate_suppressed','control_recovery','stopped','controller_halt_unavailable','solver_protocol_rejected','critic_empty_evidence_released']][-12:]
    # Model output excerpts are synthetic benchmark task data, never request headers.
    outputs=[{k:e.get(k) for k in ['event','role','stage','output']} for e in events if e.get('event') in ['role_output','solver_output']][-5:]
    for e in outputs:e['output']=str(e.get('output',''))[-5000:]
    out.append(dict(job=i,benchmark=j['benchmark'],task=j['task'],result=r,queue=queue.get('rows',{}).get(str(i)),
        config={k:cfg.get(k) for k in ['max_input_tokens','initial_output_tokens','max_output_tokens','role_max_tokens','input_cny_per_million','output_cny_per_million','request_timeout','completion_transport','stream_responses','transport_recoveries','transport_backoff_seconds','bounded_response_recovery','shared_budget']},
        events=chosen,outputs=outputs,cost=cost[-4:],transport=lines(d/'transport-events.jsonl')[-15:],
        transport_error=read(d/'transport-error.json'),recovery=lines(d/'recovery-events.jsonl')[-5:],
        mechanisms=[e for e in mechanisms if any(k in e.get('type','') for k in ['critic','verification','recovery'])][-12:],
        files=[p.name for p in d.iterdir() if p.is_file()]))
print(json.dumps(out))
