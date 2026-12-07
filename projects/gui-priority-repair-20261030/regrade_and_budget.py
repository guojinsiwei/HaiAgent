from pathlib import Path
import copy,hashlib,json,sqlite3,time
P=Path('/data/share/lizh639');A=P/'five-method-score-audit-20261030-133934';D=P/'gui-priority-repair-20261030';D.mkdir(exist_ok=True);(D/'history').mkdir(exist_ok=True)
read=lambda p:json.loads(p.read_text())
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
rows=read(A/'rows-final.json');lookup={(r['method'],r['task']):r for r in rows if r['benchmark']=='webarena_verified'};changed=[]
for record in read(A/'replays.json'):
    if record.get('corrected',{}).get('score')!=1 or record['saved_score']!=0:continue
    d=Path(record['source']);result=read(d/'result.json');archive=d/'score-correction-history-20261030'
    if archive.exists():
        assert result['official_score']==1;changed.append(dict(method=record['method'],task=record['task'],already_applied=True));continue
    assert sha(d/'result.json')==lookup[(record['method'],record['task'])]['result_sha256']
    assert sha(d/'network.har')==record['har_sha256'] and sha(d/'agent_response.json')==record['answer_sha256']
    archive.mkdir()
    for name in ['result.json','official-eval.json','grader-config.json']:(archive/name).write_bytes((d/name).read_bytes())
    cfg=copy.deepcopy(record['config']);env=cfg['environments']['__SHOPPING_ADMIN__'];env['urls']=[u.rstrip('/') if u.rstrip('/').endswith('/admin') else u.rstrip('/')+'/admin' for u in env['urls']]
    save(d/'grader-config.json',cfg);save(d/'official-eval.json',record['corrected'])
    result.update(official_score=1.0,official_status='success',grading_error=None,score_correction='shopping_admin_base_url_20261030')
    save(d/'result.json',result);save(d/'score-correction.json',dict(time=time.time(),reason='Verified original HAR replay with corrected admin base URL',original_archive=str(archive),audit=str(A),model_calls=0,har_sha256=record['har_sha256'],answer_sha256=record['answer_sha256']))
    changed.append(dict(method=record['method'],task=record['task'],before=0,after=1,source=str(d)))
save(D/'history/regrading-applied.json',dict(time=time.time(),changes=changed,model_calls=0));print(json.dumps(dict(regraded=len(changed),changes=changed)),flush=True)
budget=[]
for r in rows:
    if not (r.get('audit_stop') or r['state']=='budget_held' or (r['benchmark']=='webarena_verified' and r['task'] in ['690','693','649','636','472','779'])):continue
    if r.get('corrected_score',r['score'])==1:continue
    root=P/('kam-yz-engineering-rerun-20261029' if r['method']=='YZ' else 'opencua-matched100-20261030' if r['method']=='bare' else 'gui-methods-3x80-20261026')
    method='suz' if r['method']=='YZ' else 'opencua_baseline' if r['method']=='bare' else r['method'];bucket=r['benchmark']+'/'+method+'/'+r['task']
    with sqlite3.connect('file:'+str(root/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=30) as db:
        limits=dict(db.execute('select name,amount from limits'));charge=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0]
        total=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
    budget.append(dict(method=r['method'],benchmark=r['benchmark'],task=r['task'],cap=limits['bucket:'+bucket],spent=charge,remaining=limits['bucket:'+bucket]-charge,total_remaining=limits['total']-total,stop=r.get('audit_stop'),state=r['state']))
save(D/'history/budget-audit.json',dict(time=time.time(),tasks=budget));print(json.dumps(dict(budget_tasks=len(budget),insufficient=[r for r in budget if r['remaining']<1.1670016])),flush=True)
