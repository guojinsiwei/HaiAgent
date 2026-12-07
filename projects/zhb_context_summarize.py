from pathlib import Path
import json,collections,statistics
ls=Path('projects/zhb-context-audit-20261112.txt').read_text(encoding='utf-8-sig').splitlines()
calls=[json.loads(s[5:]) for s in ls if s.startswith('CALL ')]
rs=json.loads(next(s[6:] for s in ls if s.startswith('ROLES ')));total=sum(x['input']+x['output'] for x in rs.values())
for k,v in rs.items():print('ROLE',k,v,'share',(v['input']+v['output'])/total,'percall',(v['input']+v['output'])/v['calls'])
print('SAMPLES',len(calls),'tasks',len(set(x['task'] for x in calls)))
for role in rs:
 a=[x for x in calls if x['role']==role];chars=[sum(t['chars'] for t in x['text']) for x in a];im=[len(x['images']) for x in a]
 fields=collections.Counter()
 for x in a:
  for f in x['fields']:fields.update(f)
 print('SAMPLE_ROLE',role,'n',len(a),'chars_mean',statistics.mean(chars) if chars else None,'chars_max',max(chars) if chars else None,'images',im,'topfields',fields.most_common(12))
 for x in a[:1]:print('EXAMPLE',json.dumps(x,ensure_ascii=False))
print('LARGE')
for x in sorted(calls,key=lambda x:sum(t['chars'] for t in x['text']),reverse=True)[:8]:print(x['task'],x['frame'],x['role'],x['stage'],'chars',sum(t['chars'] for t in x['text']),'images',len(x['images']),'fields',x['fields'])
