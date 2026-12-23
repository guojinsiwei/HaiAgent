"""Verify provider receipts and export the 57 events with their original line numbers."""
import base64, collections, csv, datetime, gzip, hashlib, json
from pathlib import Path

here = Path(__file__).resolve().parent
input_data = json.loads(gzip.decompress(base64.b64decode((here/'inputs.gz.b64').read_bytes())))
attempts = input_data['attempts']
records = json.loads((here/'analysis.json').read_text())
zone = datetime.timezone(datetime.timedelta(hours=8))
def local(t):
    return datetime.datetime.fromisoformat(t.replace('Z','+00:00')).astimezone(zone).isoformat(timespec='milliseconds') if t else ''

def primary(x):
    s = x['reason']
    if s.startswith('role response'): return '上游 HTTP 502'
    if s.startswith('Unexpected'): return 'JSON 结构错误'
    if s.startswith('duplicate'): return '新候选重复'
    if s.startswith('switch'): return '换路维度不符'
    if s.startswith('invalid') and any(x['missing']): return '缺少放弃条件'
    if x.get('unknown'): return '历史证据编号过期'
    raise ValueError(s)

out = []
hashes = 0
for x in records:
    r = attempts[x['path']]
    p, = [p for p in r['physical'] if p['uid']==x['uid'] and p['event']!='start']
    if p['http']==200:
        u=p['usage']
        n, o = u['prompt_tokens'], u['completion_tokens']
        c = u.get('prompt_cache_hit_tokens',(u.get('prompt_tokens_details') or {}).get('cached_tokens',0)) or 0
        text, = [e['output'] for e in r['events'] if e['line']==x['replyLine']]
        obj=dict(id=p['completion_id'],model=p['requested'],content=text,calls=[],
                 usage=dict(prompt_tokens=n,completion_tokens=o,total_tokens=n+o,
                            prompt_tokens_details=dict(cached_tokens=c)))
        sha=hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        assert sha==p['reply_sha'] and x['match']
        assert p['requested']==p['returned']=='deepseek-v4.1-flash-1214'
        assert all(p.get(k) is None for k in ('version','snapshot','fingerprint'))
        hashes+=1
    if not x['bad']: continue
    category=primary(x)
    detail=''
    test=None
    if category=='新候选重复':
        detail='、'.join('候选%d与%s重复'%(t['index']+1,t['match']) for t in x['dups'])
        assert all(t['location']=='routes' and t['sameTarget'] for t in x['dups'])
        test=x['dropDupe']
    elif category=='历史证据编号过期':
        assert x['former']==x['unknown'] and all('routes' in loc for _,loc in x['visible'])
        for eid in x['unknown']:
            assert any(z['event']=='semantic_route_observation' and z['complete'] and z['evidence_id']==eid and z['time']<x['time'] for z in r['events'])
        detail='、'.join(x['unknown'])
        test=x['historical']
    elif category=='换路维度不符':
        assert x['changed']==['hypothesis'] and x['axis']=='mechanism'
        detail='声明改变机制，实际仅假设改变'
    elif category=='缺少放弃条件':
        assert x['abandon_in_prompt'] and all(t in ([],['abandon_when']) for t in x['missing'])
        detail='abandon_when'
    mode='沿用当前路线' if x['source']=='keep' else '按历史评分切换'
    if not x['dispatched']: mode+='，未执行'
    result='' if not test else test.get('accepted','仍被拒绝')
    comparison='' if not test or 'accepted' not in test else ('相同' if result==x['active'] else '不同')
    out.append(dict(编号=len(out)+1,事件时间北京时间=local(x['time']),题目=x['task'],重复编号=x['path'].split('/')[2],
        尝试=x['path'].split('/')[-1],中断旧尝试=x.get('interruption',''),快照时该尝试官方分=x.get('score',''),
        触发=x['kind'],主因=category,详情=detail,原路线=x['old'],处置=mode,处置后路线=x['active'],
        后续有工具分派='是' if x['dispatched'] else '否',下次采纳前或结束前的动作数=x['actions'],
        后续采纳北京时间=local(x['nextAccepted']),离线单项复核路线=result,与实际路线比较=comparison,
        HTTP=p['http'],规划Token=p.get('tokens',''),逻辑请求=x['logical'],物理请求=p['physical'],UID=p['uid'],
        模型请求=p['requested'],模型返回=p['returned'],回复哈希=p.get('reply_sha',''),
        原因原文=x['reason'],相对日志路径=r['source'],请求行=x['reqLine'],回复行=x.get('replyLine',''),事件行=x['line'],事务=x['commit']))
assert len(out)==57 and hashes==179
assert len({(row['相对日志路径'],row['事务']) for row in out})==57
with (here/'events-57.csv').open('w',encoding='utf-8-sig',newline='') as file:
    w=csv.DictWriter(file,fieldnames=list(out[0]))
    w.writeheader()
    w.writerows(out)
print(hashes, 'hashes verified')
for field in ['主因','处置','与实际路线比较']:
    print(field,collections.Counter(row[field] for row in out))
print('Changed', [row['编号'] for row in out if row['与实际路线比较']=='不同'])
