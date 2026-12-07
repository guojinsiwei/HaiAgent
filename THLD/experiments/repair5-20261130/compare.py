from pathlib import Path
import json
R=Path(__file__).resolve().parent
A=R.parents[1]/'analysis'
current=json.loads((R/'LATEST.json').read_text())
historical=json.loads((A/'audit-hld-original.json').read_text())
previous={x['task']:x for x in json.loads((A/'audit-surf3-20261127.json').read_text(encoding='utf-8-sig'))}
def known_cost(u):return (u['inputTokens']*2+u['outputTokens']*8+u['cacheReadTokens']*.04+u['cacheWriteTokens']*2)/1e6
def cache(u):return u['cacheReadTokens']/max(1,u['inputTokens']+u['cacheReadTokens']+u['cacheWriteTokens'])
rows=[]
for d in current['rows']:
    task=d['task'];h=historical[task];p=previous[task];u=h['usage'];nu=d['usage']
    rows.append(dict(task=task,phase=d['phase'],hld_reward=float(h['reward']),previous_reward=float(p['state']['reward']),new_reward=float(d['reward']) if d.get('reward') is not None else None,
      hld_tokens=sum(u[k] for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']),previous_tokens=p['tokens'],new_tokens=d['tokens'],
      hld_known_cost_cny=known_cost(u),new_known_cost_cny=known_cost(nu),hld_unknown=u.get('unknownUsageRequests',0),new_unknown=d.get('ledger',{}).get('unknown'),
      hld_cache_rate=cache(u),new_cache_rate=cache(nu),requests=d['responses'],roles=d['roles'],switches=d['switches'],protocol_errors=d['protocol_errors'],agent_error=d.get('agent_error'),engineering_failure=d.get('engineering_failure')))
summary=dict(finished=current['finished'],full_stopped=current['full_stopped'],scope='five selected historical regressions, one new paid attempt each; no full-benchmark inference',rows=rows,
    hld_passed=5,previous_passed=0,new_scored=sum(x['new_reward'] is not None for x in rows),new_passed=sum(x['new_reward']==1 for x in rows))
(R/'COMPARISON.json').write_text(json.dumps(summary,indent=2))
print(json.dumps(summary,indent=2))
