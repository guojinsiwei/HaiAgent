from pathlib import Path
import json,subprocess,shutil,hashlib
R=Path(__file__).resolve().parent
OLD=Path('/mnt/sdb/home/lizh639/longcli-hld-full20-triple-20261022')
BASE=Path('/var/tmp/lizh639-longcli-v6-raw-paired10-20261001')
RAW=Path('/var/tmp/lizh639-longcli-dh-raw-full20-20261004')
assert not (R/'ready.json').exists()
p=json.loads((OLD/'protocol.json').read_text())
p['tasks']=[t for t in p['tasks'] if t['task'] in ['cs61_fa24_hog','cs61_fa24_ants','cs61_fa24_hw08']]
p['experiment']=R.name;p['methods']=['thld']
for f in ['common.py','college_grader.py','input-manifest.json']:shutil.copy2(OLD/f,R/f)
(R/'upstream').symlink_to((OLD/'upstream').resolve(),target_is_directory=True)
from common import sha
base=json.loads((RAW/'protocol.json').read_text())['base_images']['make-pytest']
a=BASE/base['archive'];assert sha(a)==base['sha256']
tag=R.name+'/make-pytest:2015f37'
subprocess.run(['docker','import','--change','ENV PATH=/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin','--change','WORKDIR /app',str(a),tag],check=True)
for t in p['tasks']:
 assert sha(t['starter_path'])==t['starter_sha256']
 src=R/'upstream/tasks_long_cli'/t['task']
 df=R/('Dockerfile.'+t['task']);df.write_text((src/'Dockerfile').read_text().replace('tb/make-pytest:v0',tag))
 t['historical_image_id']=t['image_id'];t['image']=R.name+'/'+t['task']+':2015f37'
 subprocess.run(['docker','build','--network','none','-t',t['image'],'-f',str(df),str(src)],check=True)
 t['image_id']=subprocess.check_output(['docker','image','inspect',t['image'],'--format','{{.Id}}'],text=True).strip()
(R/'protocol.json').write_text(json.dumps(p,indent=2))
(R/'ready.json').write_text(json.dumps({'images_ready':True,'model_calls':0,'source':'original verified rootfs and Dockerfiles','tasks':[x['task'] for x in p['tasks']]}))
