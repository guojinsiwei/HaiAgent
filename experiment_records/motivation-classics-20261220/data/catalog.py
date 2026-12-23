"""Index only the official Harbor public statement cache. No run data or test files."""
import os, hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path as P
import json,subprocess as sp,re
d=P('/mnt/data3/surf3/swev-fourway-25-1207-data')
reg={e['name']:e for e in json.load((d/'registry-swebench-verified.json').open())['tasks']}
images={}
for row in sp.check_output(['docker','image','ls','--no-trunc','--format','{{.Repository}}:{{.Tag}} {{.ID}}'],text=True).splitlines():
 tag,iid=row.split()
 if tag.startswith('swebench/sweb.eval.x86_64.'):task=tag.split(':')[0].split('.')[-1].replace('_1776_','__')
 elif re.match('swev(25|35)-frozen.local/',tag):
  task=next((q for q in reg if q.replace('__','-')==tag.split('/')[1].split(':')[0]),'')
 else:continue
 if task in reg:images.setdefault(task,[]).append((tag,iid))
exclude={'psf__requests-1142','psf__requests-2317','pydata__xarray-3305','pydata__xarray-3993','pydata__xarray-6744','pytest-dev__pytest-7571','psf__requests-1766','psf__requests-6028'}
pub={p.stem:p for p in (d/'instructions').glob('*.md')}

def probe(iid):
 cmd=['docker','run','--rm','--pull','never','--network','none','--read-only',
      '--cap-drop','ALL','--pids-limit','24','--security-opt','no-new-privileges',
      '--memory','384m','--cpus','0.75','--workdir','/testbed','--entrypoint','/bin/sh',iid,
      '-euc',"""export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_OPTIONAL_LOCKS=0
git -c safe.directory=/testbed -c core.hooksPath=/dev/null -c core.fsmonitor=false rev-parse --show-toplevel HEAD 'HEAD^{tree}'
git -c safe.directory=/testbed -c core.hooksPath=/dev/null -c core.fsmonitor=false diff --no-ext-diff --no-textconv --quiet HEAD -- .
"""]
 p=sp.run(cmd,text=True,capture_output=True,timeout=45)
 if p.returncode!=0:return [p.returncode,p.stdout[:110],p.stderr[:120]]
 return p.stdout.splitlines()

HERE=P(__file__).resolve().parent
previous=exclude-{'psf__requests-1766','psf__requests-6028'}

def info(task):
    # Prefer official image if present, pin its content digest and check the worktree.
    tag,iid=sorted(images[task], key=lambda pair:not pair[0].startswith('swebench/'))[0]
    if not re.fullmatch(r'sha256:[a-f0-9]{64}',iid):raise ValueError(iid)
    result=probe(iid)
    if (len(result)!=3 or result[0]!='/testbed' or any(not re.fullmatch(r'[a-f0-9]{40}',s) for s in result[1:])):
        raise ValueError((task,result))
    wd,commit,tree=result
    issue=pub[task].read_bytes()
    return dict(task=task, path=str(pub[task]), instruction_sha256=hashlib.sha256(issue).hexdigest(),
                image_id=iid, image_tag=tag, workdir=wd, commit=commit, tree=tree,
                repo=task.rsplit('-',1)[0].replace('__','/'), registry_revision=reg[task]['git_commit_id'])

def save(name,value):
    data=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
    (HERE/name).write_bytes(data)
    print(name,len(value),hashlib.sha256(data).hexdigest(),flush=True)
if __name__=='__main__':
    os.umask(0o077)
    pool=sorted(((set(images)&set(pub))-exclude)|{'psf__requests-1142'})
    print('Matched',len(pool),'official tasks',flush=True)
    with ThreadPoolExecutor(2) as ex:
        catalog=list(ex.map(info,pool))
    save('catalog.json',catalog)

