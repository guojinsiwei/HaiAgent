"""Export only route metadata and three following public tool actions for the fixed snapshot."""
from snapshot25 import *
def main():
    os.umask(0o077)
    data=json.loads((H/'semantic-snapshot-a.json').read_bytes())
    audit=[]
    for row in data['rows']:
        if row['arm']!='delta_v4':continue
        root=H/'runs'/row['id']/'audit'
        kz=list(lines(next((root/'kz').glob('*.jsonl'))))
        cutoff=datetime.datetime.fromisoformat(row['seen'])
        before=[x for x in kz if datetime.datetime.fromisoformat(x['time'].replace('Z','+00:00'))<=cutoff]
        curr=extract(row)
        allactions=[a for s in curr['steps']for a in s['actions']]
        by={x['event']:x for x in allactions}
        for x in [a for s in row['steps']for a in s['actions']]:
            assert by[x['event']]['receipt']==x['receipt'] and by[x['event']]['id']==x['id']
        switches=[]
        for i,e in enumerate(before):
            if e['event']!='semantic_route_switched':continue
            following=[]
            for z in kz[i+1:]:
                if z['event']=='semantic_route_switched':break
                if z['event']!='semantic_route_action' or z.get('callId')not in by:continue
                f=by[z['callId']]
                following.append(dict(index=f['id'],step=f['step'],call=f['event'],cmd=clip(f['code'],560),receipt=clip(f['out'],390),route=z['route_id']))
                if len(following)==3:break
            switches.append(dict(seq=e['hostSeq'],time=e['time'],previous=e['from'],current=e['to'],condition=e['trigger']['kind'],reason=clip(e['reason'],540),after=following))
        audit.append(dict(task=row['task'],plans=sum(e['event']=='semantic_plan_accepted'for e in before),
                          blocks=sum(e['event']=='semantic_prelude_gate'for e in before),switches=switches))
    with open('switches-a.json','x')as f:json.dump(audit,f,ensure_ascii=False)
    for x in audit:print(x['task'][:31],x['plans'],x['blocks'],[(s['previous'],s['current'],[a['index']for a in s['after']])for s in x['switches']])
if __name__=='__main__':main()

