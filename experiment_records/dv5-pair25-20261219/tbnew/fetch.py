import json,hashlib,urllib.request,subprocess,tomllib,concurrent.futures,shutil,time
from pathlib import Path
root=Path(__file__).resolve().parent
repo='https://raw.githubusercontent.com/harbor-framework/terminal-bench-2-1/'
document=json.loads((root/'git-tree.json').read_bytes())
assert document['sha']=='12b7565679ce5006230b820666353673a133db93' and not document['truncated']
old=root.parents[1]/'delta-five-20261217/term/tb21'
dst=root/'tasks'
dst.mkdir(exist_ok=True)
assert hashlib.sha256((old/'dataset.toml').read_bytes()).hexdigest()=='d90b4389992d07ed6f4ab8de963a70241eaa4b60072eeaec4c3b261b6c4a6dd8'
if not (dst/'dataset.toml').exists():shutil.copyfile(old/'dataset.toml',dst/'dataset.toml')
chosen=["chess-best-move","query-optimize","schemelike-metacircular-eval","raman-fitting","merge-diff-arc-agi-task","cobol-modernization","code-from-image"]
def download(row):
 path=row['path']
 local=root/path
 if local.exists():b=local.read_bytes()
 else:
  for attempt in range(4):
   try:
    b=urllib.request.urlopen(repo+document['sha']+'/'+path,timeout=25).read()
    break
   except Exception:
    if attempt==3:raise
    time.sleep(2)
 assert hashlib.sha1(('blob '+str(len(b))+'\0').encode()+b).hexdigest()==row['sha'],path
 local.parent.mkdir(exist_ok=True,parents=True)
 if not local.exists():local.write_bytes(b)
 return path
tasks=[row for row in document['tree'] if row['type']=='blob' and any(row['path'].startswith('tasks/'+task+'/') for task in chosen) and (row['path'].split('/',2)[-1] in ('task.toml','instruction.md') or row['path'].split('/',2)[-1].startswith('tests/'))]
with concurrent.futures.ThreadPoolExecutor(7) as p:
 for path in p.map(download,tasks):print('verified',path,flush=True)
images={}
for task in chosen:
 img=tomllib.loads((dst/task/'task.toml').read_text())['environment']['docker_image']
 if img!='alexgshaw/'+task+':20251031':print(task,img);continue
 images[task]=subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',img]).decode().strip().removeprefix('sha256:')
print(images,flush=True)
(root/'images.json').write_text(json.dumps(images,indent=2))
