"""Fresh read-only multi-node experiment snapshot, no model calls or credentials."""
import json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'projects/experiment-monitor'))
import monitor
def compact(c):
    return {k:c.get(k) for k in ('method','node','root','created','status','expected','graded_count',
        'active_count','failed_count','counts','mean','successes','raw_state','controller_alive',
        'grader_alive','grading_state','errors','grading_errors','connection_ok')} | {
        'active_tasks':[{k:t.get(k) for k in ('task','state','age','tools','wire','stop_reason','fault')}
                        for t in c['tasks'] if t['state'] in ('running','stalled','awaiting_grade')],
        'failed_tasks':[{k:t.get(k) for k in ('task','state','stop_reason','fault')}
                        for t in c['tasks'] if t['state'] in ('failed','interrupted','stopped')]}
config=monitor.load_config();states={}
# Some earlier campaigns predate the desktop's narrow directory filter.
config['nodes'][0]['locations'][1]['prefixes'].append('longcli-')
for result in monitor.poll(config):monitor.update_state(states,result)
folder=ROOT/'experiment_records/progress-snapshots';folder.mkdir(exist_ok=True)
stamp=time.strftime('%Y%m%d-%H%M%S')
(folder/(stamp+'.json')).write_text(json.dumps(states,ensure_ascii=False),encoding='utf-8')
print(json.dumps({'nodes':[{'node':k,'ok':v['ok'],'error':v.get('error'),
    'campaigns':len(v.get('data',{}).get('campaigns',[]))} for k,v in states.items()],
    'snapshot':str(folder/(stamp+'.json'))},ensure_ascii=False))
history=monitor.reconcile(states,history=True)
latest={}
for c in history:
    if c['method'] not in latest or c['created']>latest[c['method']]['created']:latest[c['method']]=c
print(json.dumps({'latest_per_method':[compact(c) for c in latest.values()]},ensure_ascii=False))
print(json.dumps({'active_or_grading_campaigns':[compact(c) for c in history if c['active_count'] or
    c.get('controller_alive') or (c['counts']['awaiting_grade'] and c.get('grader_alive'))]},ensure_ascii=False))
print(json.dumps({'reconciled_main':[compact(c) for c in monitor.reconcile(states)]},ensure_ascii=False))
