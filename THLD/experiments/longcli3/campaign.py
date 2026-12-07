from pathlib import Path
import json,sys,subprocess,os,time,hashlib
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
from common import import_tree,export_tree,save
from college_grader import grade
N=Path('/mnt/sdb/home/lizh639/longcli-hld-full20-triple-20261022/runtime/node')
def main():
 key=json.load(sys.stdin)['key']
 (R/'started.json').open('x').write(json.dumps({'started':time.time(),'tasks':3,'max_tokens_each':2000000,'max_requests_each':400,'paid_retries':0}))
 for row in json.loads((R/'protocol.json').read_text())['tasks']:
  job='thld--'+row['task']; d=R/'jobs'/job; d.mkdir(parents=True,exist_ok=False)
  import_tree(row['starter_path'],d/'workspace');(d/'home').mkdir();(d/'run').mkdir()
  name='thld3-'+row['task']; status={'task':row['task'],'phase':'solving'};save(d/'status.json',status)
  mounts=[(d/'workspace','/app',False),(d/'home','/home/thld',False),(d/'run','/run',False),(R/'thld','/opt/thld',True),(R/'entry.mjs','/opt/entry.mjs',True),(R/'empty-tests','/tests',True),(N,'/opt/node',True)]
  args=['docker','run','--name',name,'--label','experiment='+R.name,'-i','--user',str(os.getuid())+':'+str(os.getgid()),'--cpus','2','--memory','8g','--pids-limit','256','--cap-drop','ALL','--security-opt','no-new-privileges','-e','HOME=/home/thld','-e','PATH=/opt/node/bin:/usr/local/bin:/usr/bin:/bin','-w','/app']
  for src,dst,ro in mounts:args+=['--mount',f'type=bind,src={src},dst={dst}'+(',readonly' if ro else '')]
  args += [row['image_id'],'/opt/node/bin/node','/opt/entry.mjs']
  try:
   task=row['instruction']+'\n\n'+(d/'workspace/INSTRUCTION.md').read_text()
   with (d/'solve.log').open('w') as log:
    proc=subprocess.run(args,input=json.dumps({'key':key,'task':task}),text=True,stdout=log,stderr=log,timeout=7300)
   status['exit_code']=proc.returncode
   result=d/'run/result/result.json'
   status['method']=json.loads(result.read_text()) if result.exists() else None
   artifact=export_tree(d/'workspace',d/'final-source.tar.gz',source_only=True)
   status['phase']='grading';save(d/'status.json',status)
   status['grade']=grade(job,d/'final-source.tar.gz',artifact['sha256'])
   status['phase']='finished'
  except Exception as e:status.update(phase='engineering_failure',error=str(e).replace(key,'[redacted]')[:1000])
  finally:
   subprocess.run(['docker','stop','-t','3',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   subprocess.run(['docker','rm',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   status['ended']=time.time();save(d/'status.json',status)
 save(R/'finished.json',{'finished':time.time()})
if __name__=='__main__':main()
