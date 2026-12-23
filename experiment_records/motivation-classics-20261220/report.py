"""Read-only paired dashboard. Does not send requests or change the queue."""
from bank import *
from collections import Counter
ARMS=('fixed','ead','rb')
INCIDENT='psf__requests-1921'
def rows(f):
    if not f.is_file():return
    with f.open('rb') as inp:
        for s in inp:
            if s.endswith(b'\n'):yield json.loads(s)
def task(a,t,versions):
    d=solved(a,t)
    st=read(d/'solved.json') if d else {}
    result=read(d/'official.json') if d and (d/'official.json').is_file() else {}
    cnt=Counter();stats=Counter();last=None
    folders=paths(a,t) if a!='induce' else [BANK/t]
    if a=='probes':folders=list((ROOT/'probes'/t/'draws').glob('*'))
    for folder in folders:
        for r in rows(folder/'calls.jsonl'):
            event=r['event']
            cnt[event]+=1
            if event=='start':continue
            versions[(a,r.get('role'),r.get('model_requested'),r.get('model_returned'),r.get('version'),r.get('system_fingerprint'),r.get('peer'),event)]+=1
            u=r.get('usage') or {}
            if event=='error':
                cnt['unknown_fees']+=int(bool(r.get('unknown')))
                cnt['malformed']+=int(r.get('error') in EMPTY)
            if r.get('step',999)<10:
                cnt['early']+=1
                cnt['early_fault']+=int(event=='error')
            if u.get('total_tokens') is not None:cnt['known']+=u['total_tokens']
            else:cnt['usage_missing']+=1
            if event=='ok':
                qty=r['stat']['prompt']+r['stat']['completion']
                cnt['accepted']+=qty
                cnt['cached']+=r['stat']['cache']
                if folder==d:cnt['solved_tokens']+=qty
            if folder==folders[-1]:last=r.get('finished')
        if folder==folders[-1] and a in (*ARMS,'source'):
            for r in rows(folder/'events.jsonl'):
                if r['type']=='tool':
                    cnt['tools']+=1
                    cnt['tools_early']+=int(r['index']<10)
                if r['type']=='model' and r['index']<10:
                    cnt['early_valid_reply']+=1
                    cnt['early_format_errors']+=int(len(re.findall(chr(96)*3+r'bash\n(.*?)\n'+chr(96)*3,r['response'],re.S))!=1)
    return dict(task=t,arm=a,attempts=len(folders),status=st.get('status'),score=result.get('score'),
                patch_bytes=st.get('patch_bytes'),last=last,counts=cnt)
def run():
    p=mkplan()
    versions=Counter()
    data={a:{t:task(a,t,versions) for t in (p['sources'] if a in ['source','induce'] else p['tasks'])} for a in (*ARMS,'source','induce','probes')}
    totals={}
    info=read(ROOT/'dispatch.json')
    for a,items in data.items():
        stats=Counter()
        for r in items.values():stats.update(r['counts'])
        totals[a]=dict(started=sum(bool(r['attempts']) for r in items.values()) if a!='induce' else len(list(BANK.glob('*/calls.jsonl'))),
            generated=sum(r['status'] is not None for r in items.values()),graded=sum(r['score'] is not None for r in items.values()),
            passed=sum(r['score']==1 for r in items.values()),live=info['stats'].get(a,{}).get('live',0),
            empty_submissions=sum(r['patch_bytes']==0 and r['status']=='Submitted' for r in items.values()),counts=stats)
    def paired(arms,exclude=False):
        tasks=[t for t in p['tasks'] if all(data[a][t]['score']!=None for a in arms) and not(exclude and t==INCIDENT)]
        both=[t for t in tasks if all(data[a][t]['score']==1 for a in arms)]
        return dict(n=len(tasks),common_pass=len(both),arms={a:dict(
                    passed=sum(data[a][t]['score'] for t in tasks),
                    known_tokens=sum(data[a][t]['counts']['known'] for t in tasks),
                    common_pass_known_tokens=sum(data[a][t]['counts']['known'] for t in both)) for a in arms})
    out=dict(time=now(),plan=p['id'],dispatch=info,groups=totals,grading=read(ROOT/'grades.json'),
             model_fields=['arm','role','requested','returned','version','fingerprint','peer','event'],
             versions=[dict(values=k,n=n) for k,n in versions.items()],
             comparisons={'+'.join(arms):dict(raw=paired(arms),without_network_incident=paired(arms,True)) for arms in (ARMS,ARMS[:2],ARMS[::2])},
             incident=INCIDENT,task_status=data)
    save(ROOT/'status.json',out)
    print(out['time'],info['stats'],info['held'],out['grading']['issues'])
    for a,row in totals.items():
        c=row['counts']
        print(a,'start/done/graded/pass',*(row[k] for k in ('started','generated','graded','passed')),'calls/errors/tools',c['ok'],c['error'],c['tools'],'known',c['known'],'empty',row['empty_submissions'])
    print('observed',set(k[2:7] for k in versions if k[-1]=='ok'))
    print('compared',out['comparisons']['fixed+ead+rb']['without_network_incident'])
if __name__=='__main__':run()

