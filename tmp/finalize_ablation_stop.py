import gzip,json,os,tarfile,time,sys
from pathlib import Path
root=Path('/mnt/sdb/home/lizh639/longcli-dh-tools-ablation40-20261008')
sys.path.insert(0,str(root))
from common import save,sha,export_tree
from docker_environment import close_owned
d=root/'jobs/dh_1234_tools--cmu15_445_p2';close_owned(d)
archive=d/'final-source.tar.gz';valid=True
try:
 with gzip.open(archive,'rb') as stream:
  while stream.read(1048576):pass
 with tarfile.open(archive) as stream:entries=len(stream.getmembers())
except (OSError,EOFError,tarfile.TarError):valid=False
if valid:artifact={'path':str(archive),'sha256':sha(archive),'entries':entries,'source_only':True}
else:
 backup=d/'final-source.interrupted.tar.gz'
 assert d.resolve().is_relative_to(root.resolve()) and not backup.exists()
 archive.rename(backup)
 artifact=export_tree(d/'workspace',archive,source_only=True)
s=json.loads((d/'health.json').read_text())
s.update(state='awaiting_grade',stop_reason='user_requested_repair_and_full_restart',artifact=artifact,
 task_processes_stopped=True,interrupted_by_user=True,ended=time.time(),updated=time.time())
save(d/'summary.json',s);save(d/'health.json',s)
receipt=json.loads((root/'user-restart-receipt.json').read_text())
receipt['errors']=[];receipt['stopped']=sorted(set(receipt['stopped']+[d.name]))
receipt['finalized']=time.time();save(root/'user-restart-receipt.json',receipt)
print(json.dumps({'old_round_stopped':True,'artifact_preserved':True,'existing_archive_valid':valid,'errors':[]}))
