"""Manually resume the paused finite queue using a protected local key file.

No key is accepted on the command line or printed. Existing mounted key files
are updated in place while every worker is held, preserving bind-mount inodes.
"""
import argparse,fcntl,json,os,pathlib,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027'
def main():
 p=argparse.ArgumentParser();p.add_argument('--key-file',required=True);p.add_argument('--concurrency',type=int,default=8);a=p.parse_args()
 assert 1<=a.concurrency<=64
 hold=Q/'control/provider-hold.json';assert hold.exists(),'Pause the queue before replacing credentials'
 value=pathlib.Path(a.key_file).read_text().strip();assert value and not any(c.isspace() for c in value)
 configs=[Q/'environments/osworld/model-config.json',Q/'environments/webarena_verified/model-config.json',P/'gui-methods-3x80-20261026/opencua-r1/environments/osworld/vlaa_gui/model-config.json']
 paths={pathlib.Path(json.loads(c.read_text())['provider_key_file']).resolve() for c in configs}
 for path in paths:
  assert path.is_relative_to(P) and path.is_file()
  # Keep the inode: Web containers already bind-mount this exact file.
  with path.open('r+') as f:
   fcntl.flock(f,fcntl.LOCK_EX);f.seek(0);f.write(value+'\n');f.truncate();f.flush();os.fsync(f.fileno())
 pause=json.loads(hold.read_text());(Q/'control'/('provider-hold-resolved-'+str(time.time_ns())+'.json')).write_text(json.dumps(pause))
 (Q/'control/concurrency.json').write_text(json.dumps({'max_active':a.concurrency}))
 hold.unlink();print(json.dumps({'resumed':True,'updated_credential_files':len(paths),'max_active':a.concurrency,'credential_displayed':False}))
if __name__=='__main__':main()
