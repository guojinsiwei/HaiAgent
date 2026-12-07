"""Read-only accounting reconciliation: retain full unknown charges, never settle."""
from pathlib import Path
import hashlib,json,sqlite3
from contextlib import closing

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def jsonlines(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]

def review_closed_reservations(root):
    root=Path(root);database=root/'budget.sqlite'
    if not database.exists():return []
    with closing(sqlite3.connect('file:'+str(database)+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        pending=[dict(row) for row in db.execute("select * from calls where status != 'settled'")]
    records=[]
    for row in pending:
        if row['status']!='reserved':raise RuntimeError('unrecognized accounting status')
        matches=[]
        for folder in sorted(root.glob('train-*')):
            files=[folder/name for name in ('result.json','controller.json','cost-ledger.jsonl','transport-events.jsonl')]
            if not all(path.is_file() for path in files):continue
            result,snapshot=read(files[0]),read(files[1]);latest={x['id']:x for x in jsonlines(files[2])}
            call=next((x for x in latest.values() if x.get('shared_id')==row['id']),None)
            if call is None:continue
            terminal=bool(snapshot.get('halted')) and any(e.get('type')=='halt' and e.get('reason')==snapshot['halted'] for e in snapshot.get('events',[]))
            finished=(result.get('phase')=='graded' or result.get('recovered_grading') is True)
            failed=any(e.get('phase')=='request_failed' and e.get('call_id')==call['id'] and
                e.get('detail',{}).get('acceptance')=='unknown' for e in jsonlines(files[3]))
            if not (terminal and finished and failed and result.get('task_id')==snapshot.get('taskId') and
                result.get('model_requests')==len(latest) and call.get('status')=='reserved' and
                call.get('role')==row['role'] and abs(call['charge_cny']-row['charge'])<1e-12):
                raise RuntimeError('unsettled request lacks matching terminal and transport proof')
            matches.append({'reservation':row,'classification':'closed_request_cost_unknown',
                'proofs':{str(path.relative_to(root)):digest(path) for path in files},'retained_cny':row['charge']})
        if len(matches)!=1:raise RuntimeError('unsettled reservation may still be in flight; review before continuing')
        records.extend(matches)
    # This is only a review record. The SQLite row remains reserved and its full
    # charge continues to count in SharedBudget.reserve, including after restart.
    report={'schema_version':1,'database_mutated':False,'records':records}
    output=root/'retained-reservations.json';temporary=root/'retained-reservations.tmp'
    temporary.write_text(json.dumps(report,indent=2)+'\n');temporary.replace(output)
    return records

def validate_resume_source(root, label, task, runtime_sha256, parent_config):
    root=Path(root);folder=root/label
    files=[folder/name for name in ('result.json','controller.json','batch-source.json','config.json','task.json')]
    if not all(path.is_file() for path in files):raise ValueError('incomplete saved training task: '+label)
    result,snapshot,source,config,saved_task=map(read,files)
    if result.get('task_id')!=task['id'] or source.get('taskId')!=task['id'] or saved_task!=task:
        raise ValueError('saved task identity changed')
    if snapshot!=source or not source.get('halted') or not any(e.get('type')=='halt' and e.get('reason')==source['halted'] for e in source.get('events',[])):
        raise ValueError('saved source differs from terminal controller')
    if config.get('collaboration_source_sha256')!=runtime_sha256 or source.get('collaborationEvolution')!=parent_config:
        raise ValueError('saved source/runtime parent changed')
    if any(config.get(k)!='low' for k in ('solver_reasoning_effort','role_reasoning_effort')):
        raise ValueError('saved training effort changed')
    return folder/'batch-source.json',{str(path.relative_to(root)):digest(path) for path in files}
