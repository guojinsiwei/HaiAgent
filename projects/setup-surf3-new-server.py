import getpass,hashlib,json,os,stat,subprocess,time
from pathlib import Path
import paramiko

HOST='172.16.108.228';USER='surf3';ALIAS='surf3-new'
HERE=Path(__file__).resolve().parent
RECEIPT=HERE/'surf3-new-connection.json'
def receipt(stage,**extra):
 p=RECEIPT.with_suffix('.tmp');p.write_text(json.dumps({'stage':stage,'host':HOST,'user':USER,'at':time.time(),**extra},ensure_ascii=False,indent=2),encoding='utf8');p.replace(RECEIPT)
def main():
 print('SSH setup: surf3@172.16.108.228\nEnter the server password here. Input is hidden.\n',flush=True)
 receipt('waiting_for_password')
 password=getpass.getpass('Server password: ')
 sshdir=Path.home()/'.ssh';sshdir.mkdir(exist_ok=True)
 known=sshdir/'known_hosts';client=paramiko.SSHClient()
 if known.exists():client.load_host_keys(str(known))
 client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
 client.connect(HOST,username=USER,password=password,look_for_keys=False,allow_agent=False,timeout=20,auth_timeout=30,banner_timeout=20)
 del password
 receipt('authenticated')
 keypath=sshdir/'surf3_172_16_108_228'
 if keypath.exists():key=paramiko.RSAKey.from_private_key_file(str(keypath))
 else:
  key=paramiko.RSAKey.generate(3072);key.write_private_key_file(str(keypath))
 public=key.get_name()+' '+key.get_base64()+' codex-surf3-new-local-key'
 keypath.with_suffix('.pub').write_text(public+'\n',encoding='ascii')
 sftp=client.open_sftp();home=sftp.normalize('.');remote=home+'/.ssh'
 try:attrs=sftp.lstat(remote)
 except FileNotFoundError:sftp.mkdir(remote,0o700);attrs=sftp.lstat(remote)
 if not stat.S_ISDIR(attrs.st_mode):raise RuntimeError('Remote .ssh must be a real directory')
 sftp.chmod(remote,0o700);authorized=remote+'/authorized_keys'
 try:
  attrs=sftp.lstat(authorized)
  if not stat.S_ISREG(attrs.st_mode):raise RuntimeError('authorized_keys must be a regular file')
  with sftp.open(authorized,'r') as f:existing=f.read().decode()
 except FileNotFoundError:existing=''
 if key.get_base64() not in [line.split()[1] for line in existing.splitlines() if len(line.split())>=2]:
  with sftp.open(authorized,'a') as f:f.write(('' if not existing or existing.endswith('\n') else '\n')+public+'\n')
 sftp.chmod(authorized,0o600);sftp.close()
 hostkey=client.get_transport().get_remote_server_key()
 if not known.exists():known.touch()
 hosts=paramiko.HostKeys(str(known));hosts.add(HOST,hostkey.get_name(),hostkey);hosts.save(str(known))
 check=paramiko.SSHClient();check.load_host_keys(str(known));check.connect(HOST,username=USER,pkey=key,look_for_keys=False,allow_agent=False,timeout=20)
 check.close()
 config=sshdir/'config';old=config.read_text(encoding='utf8') if config.exists() else ''
 import re
 if re.search(r'^Host\s+.*\bsurf3-new\b',old,re.M):raise RuntimeError('Alias surf3-new already exists; key login verified, inspect config before changing it')
 if config.exists():config.with_name('config.before-surf3-new-'+time.strftime('%Y%m%d-%H%M%S')).write_text(old,encoding='utf8')
 entry='\nHost '+ALIAS+'\n    HostName '+HOST+'\n    User '+USER+'\n    IdentityFile ~/.ssh/'+keypath.name+'\n    IdentitiesOnly yes\n    ServerAliveInterval 30\n    ServerAliveCountMax 3\n'
 with config.open('a',encoding='utf8') as f:f.write(entry)
 result=subprocess.run(['ssh','-n','-o','BatchMode=yes','-o','ConnectTimeout=15',ALIAS,'hostname; whoami; nproc; free -h; df -h /; test ! -e /dev/kvm || ls -l /dev/kvm; command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || true'],capture_output=True,text=True,timeout=45)
 if result.returncode:raise RuntimeError('OpenSSH verification failed: '+result.stderr[:600])
 receipt('complete',alias=ALIAS,public_key_sha256=hashlib.sha256(key.asbytes()).hexdigest(),environment=result.stdout,ssh_batch_mode_verified=True)
 client.close();print('\nSUCCESS: password-free SSH verified. Use: ssh '+ALIAS+'\n'+result.stdout,flush=True)

if __name__=='__main__':
 try:main()
 except Exception as e:
  receipt('failed',error_type=type(e).__name__,error=str(e));print('\nSETUP FAILED: '+type(e).__name__+': '+str(e),flush=True)
  time.sleep(12)
