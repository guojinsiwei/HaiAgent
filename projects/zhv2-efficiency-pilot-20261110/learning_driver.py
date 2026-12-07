from pathlib import Path
import subprocess,os,json,time
from pilot import R,PY,verify,write,stopped
verify();assert not (R/'learning-probe-launch.json').exists()
write(R/'learning-probe-launch.json',{'at':time.time(),'pid':os.getpid(),'calls_max':4,'published':False})
done=[];error=None
for v,lane in [('current','learn_task'),('zhv2','learn_task'),('zhv2','learn_workflow'),('current','learn_workflow')]:
 if stopped():error='user stop';break
 p=subprocess.run([PY,'-u',str(R/'pilot.py'),'learning','--variant',v,'--lane',lane],stdin=subprocess.DEVNULL)
 done.append({'variant':v,'lane':lane,'exit_code':p.returncode})
 write(R/'learning-probe-progress.json',{'at':time.time(),'completed':done})
 if p.returncode:error='request failed; original outcome preserved; no resend';break
write(R/'learning-probe-completion.json',{'at':time.time(),'jobs':done,'error':error,'published':False})
