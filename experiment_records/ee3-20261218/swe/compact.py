from inspect_blind import *
def cln(c):
 c=re.sub(r"(?:/opt/miniconda3/envs/testbed/bin/|/opt/miniconda3/bin/|cd /testbed && |cd /testbed; |source (?:.*?activate|.*?conda.sh).*?&& |conda (?:run -n|activate) testbed(?: &&|;)? |python(?:3)? -c [\"']?|python(?:3)? - (?:<<'?\w+'?|<<\"?\w+\"?)|python(?:3)? -m |/testbed/)",'',c)
 return norm(c)
def out(o,d):
 o=re.sub(r'(?:\[stderr\]|\[stdout\]|<output>|</output>|\.\.\.+|[=]{4,}|-{4,}|\s*\[\s*\d+%\]\s*)',' ',o)
 z=[m for m in o.splitlines() if not re.search(r'^(?:\s*$|.*?(?:DeprecationWarning|FutureWarning|UserWarning|warnings\.warn\(|PytestUnknown|PytestRemoved))',m)]
 return shorten(' '.join(z),d)
def show(i,size=95,x=1,y=1000):
 k=order[i];v=records[k];print(i,v['task'].split('-')[-1])
 for a in v['steps'][x-1:y]:
  n=a['n'];t=a['turn'];cmd=a['cmd'];c=cln(cmd);o=a['out']; s=f"{n}.{t}"
  if re.match('^(?:edit|write) ',c):
   if 'Error:' in o: continue
   m=re.search(r'"file_path": "([^"]+)"',c);print(s,'*',m[1].split('/')[-1] if m else c[:16]); continue
  if re.match('^(?:glob|grep|read|ls |cat |sed -n|find |git |git$|head|tail|wc|nl |rg |awk |which |env |pwd|diff |md5|cp |rm |echo |uname |du |sort |test -|cut |basename )',c) and not re.search(r'(?:&&|;).*(?:python|pytest |(pylint|tox) )',cmd) and not re.search(r'\b(?:[1-9]\d* failed|(?:Assertion|Attribute|Value)Error:|[1-9]\d* passed)',o):
   if size<=110 or n not in v['hits']:continue
  if re.search(r'no module named|No tests ran|command not found|no such file or directory',o,re.I) and len(o)<900 and ' passed' not in o:continue
  if re.search(r'^(?:cat|python|conda) [-]?-?(?:version|env|list|help|info)',cmd):continue
  print(s,shorten(c,30 if size<110 else 80),'→',out(o,size))
if __name__=='__main__':
 for arg in sys.argv[1:]:
  z=[int(a) for a in arg.split(':')]
  if len(z)==2:
   for i in range(*z):show(i)
  else:show(*z)
