from pathlib import Path
import base64,json,secrets,subprocess,time
r=Path(__file__).resolve().parent
def cmd(name):return 'python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode((r/name).read_bytes()).decode()+'\'))"'
ssh=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','IPQoS=none','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
token=secrets.token_hex(32)
with (r/'direct-cache-source.log').open('wb') as log:
    server=subprocess.Popen(ssh+['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd('cache_server.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True)
    server.stdin.write(json.dumps(dict(token=token)));server.stdin.close()
    receipt=json.loads(server.stdout.readline());(r/'CACHE-SERVER.json').write_text(json.dumps(receipt));print(json.dumps(receipt),flush=True)
    result=subprocess.run(ssh+['surf3-new',cmd('cache_fetch.py')],input=json.dumps(dict(token=token,port=receipt['port'])),text=True)
    print('fetch_exit',result.returncode,flush=True)
    server.terminate()
    raise SystemExit(result.returncode)
