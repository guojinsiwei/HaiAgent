"""Offline evidence audit. Never changes task inputs, original grades or agents."""
from pathlib import Path
import collections,hashlib,json,re,shutil,tarfile,urllib.parse
from email.parser import BytesParser
from email.policy import default
P=Path('/data/share/lizh639');A=P/'yz-semantic-audit-20261030-103405';D=A/'case-evidence';D.mkdir(exist_ok=True)
def read(path):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {}
index={r['local']:r for r in read(A/'index.json')};cohort=read(A/'cohort.json');rows=[];pictures=[]
frame_tasks={'460':[0,3,4,7,8,9],'782':[15,16,20,32,40,44,45],'115':[8,9,18,19,20,21,22,23],
    '244':[13,15,16,17,18],'649':[11,12,13],
    '5c1a6c3d-c1b3-47cb-9b01-8d1b7544ffa1':[24,25,26,27,28],
    '3b27600c-3668-4abd-8f84-7bcdebbccbdb':[13,15,19,20,55,56]}
for selected in cohort:
    if not selected['selected']:continue
    entry=index[selected['selected']];source=Path(entry['source']);task=entry['task']
    if task in frame_tasks:
        dest=D/task;dest.mkdir(exist_ok=True);c=read(source/'controller.json');frames={f['id']:f for f in c.get('frames',[])}
        for n in frame_tasks[task]:
            p=source/'frames'/('F'+str(n)+'.png')
            if p.exists():
                raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest();assert digest==frames['F'+str(n)]['sha256']
                (dest/p.name).write_bytes(raw);pictures.append(dict(task=task,frame=p.stem,sha256=digest))
    if entry['benchmark']!='webarena_verified' or entry['score']!=0:continue
    result=read(A/entry['local']/'result.json')
    if 'budget' in str(result.get('agent_status','')).lower():continue
    grade=read(A/entry['local']/'official-eval.json');cfg=read(source/'grader-config.json')
    har=read(source/'network.har');events=har.get('log',{}).get('entries',[])
    attempts=[]
    for ev in grade.get('evaluators_results',[]):
        if ev.get('evaluator_name')!='NetworkEventEvaluator':continue
        expected=ev['expected'];pattern=expected.get('url',{}).get('base_url','')
        candidates=[]
        for event in events:
            req=event['request'];url=req['url'];normalized=url
            for placeholder,env in cfg.get('environments',{}).items():
                for base in env.get('urls',[]):
                    if normalized.startswith(base):normalized=placeholder+normalized[len(base):];break
            urlbase=normalized.split('?',1)[0]
            stripped=urlbase.replace('__SHOPPING_ADMIN__/admin/','__SHOPPING_ADMIN__/',1)
            exact=bool(re.fullmatch(pattern,urlbase)) if pattern else False
            alternative=bool(re.fullmatch(pattern,stripped)) if pattern else False
            if not (exact or alternative):continue
            params=req.get('postData',{}).get('params',[])
            values={item['name']:item.get('value') for item in params}
            post=req.get('postData',{});mime=post.get('mimeType','')
            if not values and post.get('text'):
                if mime.startswith('multipart/form-data'):
                    message=BytesParser(policy=default).parsebytes(('Content-Type: '+mime+'\r\nMIME-Version: 1.0\r\n\r\n'+post['text']).encode())
                    for part in message.iter_parts():
                        name=part.get_param('name',header='content-disposition')
                        if name:values[name]=(part.get_payload(decode=True) or b'').decode('utf-8',errors='replace')
                else:values={k:v[-1] for k,v in urllib.parse.parse_qs(post['text'],keep_blank_values=True).items()}
            keys=(expected.get('post_data') or {}).keys()
            filtered={k:values.get(k) for k in keys}
            candidates.append(dict(url=url,method=req['method'],status=event['response']['status'],
                original_url_matches=exact,admin_prefix_removed_matches=alternative,
                expected_fields=filtered,expected_fields_exact_match=all(str(filtered[k])==str(expected['post_data'][k]) for k in keys)))
        attempts.append(dict(expected=expected,original_status=ev['status'],candidates=candidates))
    errors=collections.Counter(str(e['response']['status']) for e in events if e['response']['status']>=400)
    rows.append(dict(task=task,source=str(source),agent_status=result.get('agent_status'),har_entries=len(events),
        request_errors=errors,network_evaluators=attempts))
(D/'network-audit.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
(D/'frames-manifest.json').write_text(json.dumps(pictures,indent=2))
archive=A/'case-evidence.tar.gz'
with tarfile.open(archive,'w:gz') as tar:tar.add(D,arcname='case-evidence')
print(json.dumps(dict(archive=str(archive),bytes=archive.stat().st_size,frames=len(pictures),failed_web_tasks=len(rows),
    network_summaries=[dict(task=r['task'],evaluators=len(r['network_evaluators']),
        prefix_candidates=sum(len([c for c in e['candidates'] if c['admin_prefix_removed_matches'] and not c['original_url_matches']]) for e in r['network_evaluators'])) for r in rows])))
