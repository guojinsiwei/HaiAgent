"""Read-only collector. Run from the parent of batch directories, using cohort.json as input.
Only hashed commands/reads and planning metadata are exported. No request bodies or tool outputs.
"""
import json, re, hashlib
from collections import Counter
from pathlib import Path as P

def H(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:20]
def read(p):
    return json.loads(p.read_bytes())
def rows(p):
    with p.open('rb') as f:
        for b in f:
            if b.strip():yield json.loads(b)
def actions(d):
    seen, prior, pending, calls = set(), set(), {}, []
    for i,x in enumerate(rows(d/'dsh.jsonl'),1):
        if x.get('type')=='tool_call':
            if x.get('callId'):pending[x['callId']]=(i,x)
        if x.get('type')!='tool_result':continue
        if x.get('callId') not in pending:
            calls.append(dict(result_line=i,tool='unpaired',ok=False))
            continue
        line,call=pending.pop(x['callId'])
        args=call['input']
        t=call['tool']
        entry=dict(line=line,result_line=i,tool=t,ok=x.get('status')=='completed',args=H(args))
        if t=='read' and entry['ok']:
            s=str(x['result'])
            path=re.search(r'<path>(.*?)</path>',s)
            body=re.search(r'<content>\s*\n(.*?)(?:</content>|$)',s,re.S)
            if path and body:
                key=(path[1],args.get('offset'),args.get('limit'))
                pts={(path[1],int(k),v) for k,v in re.findall(r'^(\d+): ?(.*)$',body[1],flags=re.M)}
                if pts:
                    entry.update(file=H(path[1]),off=key[1],lim=key[2],numbered=len(pts),new=len(pts-seen),fresh=key not in prior)
                    seen.update(pts)
                    prior.add(key)
        calls.append(entry)
    return calls

def planners(d):
    files=list((d/'kz').glob('*.jsonl'))
    assert len(files)==1
    result=[]
    cur=None
    for i,e in enumerate(rows(files[0]),1):
        k=e.get('event')
        if k=='role_request' and e.get('role')=='semantic_planner':
            p=e['payload']
            cur=dict(line=i,stage=p['stage'],trigger=(p.get('trigger') or {}).get('kind'),prompt=H([e['system'],p,e['route']]),
                     memories=[{key:m.get(key) for key in ['id','identity','current','origin','kind','applicability']} for m in p.get('memories',[])],
                     reviews=[],acted=[],status='no_plan')
            result.append(cur)
        if cur is None: continue
        if k=='role_response' and e.get('role')=='semantic_planner':
            try:
                obj=json.loads(e['output'].strip().removeprefix('```json').removesuffix('```'))
                cur['proposals']=[H([x.get('hypothesis'),x.get('mechanism'),x.get('target')]) for x in obj.get('new_routes',[])]
            except (ValueError,AttributeError):cur['parse_unknown']=True
        if k in ('semantic_route_selected','semantic_route_switched'):
            cur.update(status=k,choice_line=i,source=e.get('source'),before=e.get('from'),after=e.get('to'),
                       dimension=(e.get('contrast') or {}).get('dimension'),revision=e.get('revision'))
        if k=='semantic_memory_review':
            cur['reviews'].extend([[x['id'],x['decision']] for x in e['memory_use']])
        if k=='semantic_route_execution' and cur.get('after')==e.get('route_id'):
            cur['acted'].append([i,e.get('kind'),e.get('evidence_id'),e.get('repeat')])
    return result

def skills(d):
    panels=[];ver=[];last={}
    for i,x in enumerate(rows(d/'recuris/events.jsonl'),1):
        if x['event']=='pre_step_state':
            panel=x['panel']
            panels.append([i,[[s.get('id'),H(s.get('content'))] for s in panel.get('delivered_skills',[])]])
        if x.get('op')=='verification':
            v=x['result']
            last[v['goal']['id']]=[i,H(v['goal']['description']),H(v['goal']['verification'])]
        if x['event']=='verification_execution_complete':
            g=x['goal_id']
            ver.append([i,g,x.get('exit_code'),last.get(g)])
    return panels,ver

def collect(root,cohort):
    for item in cohort:
        d=root/item['batch']/('five' if item['wave']=='A' else 'live')/'runs'/item['job']/'parent/audit'
        assert read(d/'official.json')['score']==item['score'],item['job']
        z=read(d/'pair-identity.json')
        assert z['task']==item['id'] and z['source']==item['source']
        ev=list(rows(d/'provider-events.jsonl'))
        req={e['lease']:e for e in ev if e['event']=='request'}
        ident={e['lease']:e for e in ev if e['event']=='llm_identity'}
        ok={e['lease']:e for e in ev if e['event']=='settlement_accepted'}
        assert req.keys()==ok.keys()==ident.keys() and len(ok)==item['requests']
        assert sum(e['tokens'] for e in ok.values())==item['tokens']
        assert all(e['endpoint']=='https://api-cn.relaycore.cn/v1/responses' and e['requested_model']=='gpt-6.2-sol' for e in req.values())
        versions=Counter(tuple(e.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint')) for e in ident.values())
        out=dict(item,actions=actions(d),versions=[[*k,n] for k,n in versions.items()])
        if item['arm']=='recuris':out['panels'],out['verify']=skills(d)
        else:out['plans']=planners(d)
        yield out
if __name__=='__main__':
    for item in collect(P('.'),read(P('cohort.json'))):
        print(json.dumps(item,separators=(',',':')))

