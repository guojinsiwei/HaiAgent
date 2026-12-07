"""Drain the preserved original control evaluation and resume its scored stream."""
from pathlib import Path
import json,os,subprocess,sys,time

OLD=Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-online-20261105')
HERE=Path(__file__).resolve().parent
ARM='without_collaboration'

def read(p):return json.loads(p.read_bytes())
def save(p,v):
    t=p.with_suffix('.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2));t.replace(p)

def main():
    marker=HERE/'control-handover.json'
    state=read(OLD/'arms'/ARM/'status.json');end=len(state['results']);work=OLD/'arms'/ARM/'updates'/str(end)
    if end%10 or end==0:raise RuntimeError('control handover must be on scored batch boundary')
    save(marker,{'status':'waiting_for_preserved_evaluation','after_episode':end,'pid':os.getpid(),'started':time.time()})
    deadline=time.monotonic()+7200
    while True:
        active=[]
        for line in subprocess.check_output(['ps','-eo','pid=,stat=,args='],text=True).splitlines():
            fields=line.strip().split(None,2)
            if len(fields)==3 and str(work)+'/' in fields[2] and not fields[1].startswith('Z'):active.append(int(fields[0]))
        if not active:break
        if any((OLD/n).exists() for n in ['USER-STOP.json','STOP-REQUEST.json']):raise RuntimeError('user stop')
        if time.monotonic()>deadline:raise RuntimeError('preserved evaluation still running; intervention required')
        time.sleep(15)
    plan=read(OLD/'plan.json')
    current=json.loads(subprocess.check_output([plan['node'],str(OLD/'runtime/cli.mjs'),'runtime-config',
        '--registry',str(OLD/'arms'/ARM/'registry'),'--mode','enforce'],text=True))
    if len(state['updates'])<end//10:
        if (work/'summary.json').exists():summary=read(work/'summary.json')
        else:
            before=state['results'][-1]['version']
            initial=read(OLD/'arms'/ARM/'initial.json')['config']
            if current['config']['workflow']!=initial['workflow']:raise RuntimeError('control graph changed')
            summary={'before_version':before,'after_version':current['registry_version_id'],
                'learning':read(work/'learning/status.json'),
                'evaluation':read(work/'evaluation-result.json') if (work/'evaluation-result.json').exists() else
                    {'status':'engineering_error','reason':'preserved evaluator exited without result; no replay'},
                'published':before!=current['registry_version_id'],'workflow_changed':False,
                'task_experiences':sum(e.get('kind')=='task' for e in current['config']['experiences']),
                'collaboration_experiences':0,'recovered_after_scheduler_handover':True}
            save(work/'summary.json',summary)
        if summary['after_version']!=current['registry_version_id']:raise RuntimeError('control version mismatch')
        state['updates'].append(summary);save(OLD/'arms'/ARM/'status.json',state)
    save(marker,{'status':'resuming_preserved_control','after_episode':end,'pid':os.getpid(),'time':time.time(),
        'original_results_retained':True,'original_registry_retained':True})
    os.execv(plan['python'],[plan['python'],str(HERE/'stream_runner.py'),str(OLD),
        '--arms',ARM,'--resume'])

if __name__=='__main__':
    try:main()
    except Exception as e:
        save(HERE/'control-handover-error.json',{'error':str(e),'time':time.time()});raise
