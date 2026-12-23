"""A single delayed, protocol-qualified recovery of interrupted full issues only."""
import delta_recover as app
from delta_common import *
B=app.B
def eligible(t):
    d=B/'full'/t
    if any(d.glob('attempt-*/official.json')) or any(d.glob('attempt-*/solved.json')):return False
    trials=sorted(d.glob('attempt-*'))
    if [f.name for f in trials]!=['attempt-01','attempt-02']:return False
    for a in trials:
        if not (a/'failed.json').exists():return False
        err=read(a/'failed.json')['error']
        if not re.search('thinking on|unaccounted output|empty model content|HTTP 50[234]|timed out|RemoteDisconnected|Connection reset|protocol unhealthy',err):return False
        journal=a/'calls.jsonl'
        if journal.exists() and json.loads(journal.read_bytes().splitlines()[-1])['event']=='start':return False
    return True
def record(state,**extra):
    pending=[t for t in mkplan()['tasks'] if eligible(t)]
    row=dict(at=now(),state=state,pid=os.getpid(),pending=pending,**extra)
    save(B/'tail.json',row);print(row,flush=True)
    return pending
if __name__=='__main__':
    single=singleton('delta-confirmed-tail')
    if '--test' in sys.argv:
        print('Eligible only after lock release and requalification:',[t for t in mkplan()['tasks'] if eligible(t)])
        sys.exit()
    record('waiting_for_primary_lock')
    while not app.stopped():
        try:guard=singleton('delta-confirmed');break
        except BlockingIOError:time.sleep(45)
    if app.stopped() or read(B/'state.json')['phase']!='review':
        record('stopped');sys.exit()
    if not record('rechecking'):sys.exit()
    app.prepare()
    selected=read(B/'selected.json')
    cfg=selected['config']
    assert cfg==read(B/'full/design.json')['spec']['effective_config']
    assert read(B/'full/design.json')['files']['delta_recover.py']==sha((ROOT/'delta_recover.py').read_bytes())
    for i in range(3):
        if app.stopped():break
        if i:time.sleep(900)
        if app.stopped():break
        wire.EXP=EXP+'/delta01/confirmed/tail-qualification'
        if app.gated(cfg,'tail-'+str(i),selected['tag']):break
    else:
        record('awaiting_healthy_transport');sys.exit()
    if app.stopped():record('stopped');sys.exit()
    app.bind(cfg)
    for t in record('qualified'):
        if not eligible(t) or app.stopped():continue
        d=B/'full'/t/'attempt-03'
        save(d/'recovery.json',dict(at=now(),reason='two interrupted attempts; fresh environment and counters after requalification',protocol=selected,script=sha(P(__file__).read_bytes())))
        try:
            rec=app.full.run(ITEMS[t],'delta','',d,app.full.plan,client_cls=app.full.FullClient)
            app.full.mark(t,d,rec)
        except Exception as e:
            record('attention',task=t,error=redact(e));sys.exit()
    record('review')

