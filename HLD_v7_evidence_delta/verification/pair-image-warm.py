"""Restore and attest the task images incrementally, without model access."""
import concurrent.futures
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import time

from image_readiness import ensure, local
from storage import atomic_json


ROOT = Path(__file__).resolve().parent
IMAGE_CACHE = ROOT/'image-cache'
ADMISSIONS = ROOT/'image-admissions'
MIN_FREE = 35 * 2**30
CONFIG_FIELDS = ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')


def read(path):
    return json.loads(path.read_bytes())


def fingerprint(doc):
    content=dict(rootfs=doc['RootFS'], arch=doc['Architecture'], os=doc['Os'],
                 config={k:doc['Config'].get(k) for k in CONFIG_FIELDS})
    return hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()


def admit(task):
    path=IMAGE_CACHE/task/'ready.json'
    old=read(path)
    image=local(old['image'])
    if not image:
        return False
    sig=fingerprint(image)
    lock=read(ROOT/'environment-locks'/f'{task}.json')
    if sig not in lock['images']['main']:
        raise RuntimeError('Installed image differs from frozen task fingerprint')
    if old['image_id']!=image['Id']:
        backup=path.with_name('original-ready.json')
        if not backup.exists():
            atomic_json(backup,old)
        atomic_json(path,dict(old, image_id=image['Id'], paired_identity='archived_layer_config_fingerprint'))
    atomic_json(ADMISSIONS/f'{task}.json',dict(task=task,image=old['image'],image_id=image['Id'],fingerprint=sig))
    print(task,'ready',flush=True)
    return True


def restore(task):
    try:
        if admit(task):
            return task,True
        folder=IMAGE_CACHE/task
        pin=folder/'source.json'
        if not pin.exists():
            old=read(folder/'ready.json')
            repo=old['image'].rsplit(':',1)[0]
            archived=[n.split('@',1)[1] for n in old.get('repo_digests',[]) if n.startswith(repo+'@sha256:')]
            assert len(archived)==1
            atomic_json(pin,dict(task=task,image=old['image'],digest=archived[0],source='archived_repository_digest'))
        while shutil.disk_usage('/var/lib/docker').free<MIN_FREE:
            time.sleep(30)
        try:
            ensure(task)
        except Exception:
            # The Docker ID may change across stores even for the same pinned
            # manifest. Admission still requires the original layers and config.
            if not admit(task):
                raise
            return task,True
        assert admit(task)
        return task,True
    except Exception as error:
        atomic_json(IMAGE_CACHE/task/'pair-warm-error.json',dict(task=task,error_type=type(error).__name__,
                    message=str(error)[-1000:]))
        print(task,'image held',type(error).__name__,flush=True)
        return task,False


def main():
    tasks=[r['name'] for r in read(ROOT/'tasks.json')['tasks']]
    pending=[]
    for task in tasks:
        if (ADMISSIONS/f'{task}.json').exists():
            continue
        try:
            if not admit(task):
                pending.append(task)
        except RuntimeError as error:
            atomic_json(IMAGE_CACHE/task/'pair-warm-error.json',dict(task=task,message=str(error)))
            print(task,'local image held',flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(restore,pending))
    missing=[t for t in tasks if not (ADMISSIONS/f'{t}.json').is_file()]
    atomic_json(ROOT/'image-warm-summary.json',dict(total=len(tasks),ready=len(tasks)-len(missing),held=missing))
    return 1 if missing else 0


if __name__=='__main__':
    with (ROOT/'image-warm.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        raise SystemExit(main())
