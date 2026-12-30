from blind import *
rs,ss,t=load()
for (task,n),g in triples(rs).items():
 if 'gym'!=g['rb']['group']:continue
 print('task',task,'prior',[(v[0],clip(str(v[1]),42)) for v in ss[task]['pre'][-2:]])
 for r in sorted(g.values(),key=lambda x:x['blind']):
  print(r['blind'],len(r['actions']))
  for i,(tool,c,_,o,h) in enumerate(r['actions'][:int(sys.argv[1])],1):
   if tool in ('edit','write'):print(i,tool,c.get('file_path'));continue
   if tool=='bash' and re.search(r'(?:^|\s|;|/)(?:python|pytest|pydantic|conan|tox|sh|bash|hydra)',c.get('command','')):
    print(i,clip(c['command'],98),'=>',clip(o,130))
  if not any(y[0]=='bash' for y in r['actions'][:12]):print(co.Counter(a[0] for a in r['actions'][:12]))
