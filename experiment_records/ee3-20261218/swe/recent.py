from compact import *
x,y,t=map(int,sys.argv[1:4])
for i in range(x,y):
 v=records[order[i]];print(i,v["task"].split('-')[-1]); seen=set()
 for a in v['steps'][t-1:]:
  n=a['n'];c=a['cmd'];o=norm(a['out']);s=f"{n}.{a['turn']}"
  if re.match(r'^(?:edit|write) ',c):
   if 'Error:' in o:continue
   if 'edit' in c[:5]:
    m=re.search(r'"file_path": "([^"]+)"',c)
    print(n,'*',m[1].split('/')[-1] if m else c[:16])
   continue
  if re.match('^(?:glob|grep|read) ',c) and '{' in c[:7]:continue
  c=cln(c)
  h= re.sub(r'\d+|/tmp/[^ /\']+','',c[:135])
  oe= re.search(r'(?:\d+ failed|\b\w+Error: [^\n]{0,75}|^F[\s.F]|AssertionError|Traceback|\[exit code: [^0])',o)
  if not oe and re.match('^(?:ls |cat |sed |find |git |git$|head|tail|wc|nl |rg |awk |which |env |pwd|diff |md5|cp |rm |echo |uname |du |sort |test -|cut |basename |grep |pip |type |command |readlink)',c) and not re.search(r'(\d+ (?:failed|passed|errors?)|PASS |FAIL|BUG|expected|Traceback|[A-Za-z]+Error:|\bTrue\b|\bFalse\b)',o):continue
  oe=oe[0] if oe else ''
  if 'invalid justification' in o or 'Error: sandbox' in o or 'No module named' in o or 'command not found' in o or 'No matching distribution' in o or (h,oe) in seen:continue
  seen.add((h,oe))
  if oe in o[:20] or oe in o[-55:]:oe=''
  print(s,shorten(c,20),'→',out(o,72),shorten(oe,55))
