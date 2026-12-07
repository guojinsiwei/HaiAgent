"""Bounded one-client read-only export of public benchmark dependency archives."""
from pathlib import Path
from http.server import HTTPServer,BaseHTTPRequestHandler
import hmac,json,os,secrets,socket,sys,time,shutil
payload=json.load(sys.stdin);token=payload['token'];deadline=time.monotonic()+3600
root=Path('/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126')
specs=json.loads((root/'ready.json').read_text())['tasks']
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        if self.client_address[0]!='172.16.108.228' or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):
            self.send_error(403);return
        try:
            parts=self.path.strip('/').split('/');assert len(parts)==2
            index=int(parts[0]);assert 0<=index<len(specs) and parts[1] in ('ready.json','dependencies.tar')
            s=specs[index];p=Path(s['base'])/'dependency-cache'/s['task']/parts[1]
            with open(p,'rb',opener=lambda path,flags:os.open(path,flags|os.O_NOATIME)) as f:
                self.send_response(200);self.send_header('Content-Length',str(os.fstat(f.fileno()).st_size));self.end_headers()
                shutil.copyfileobj(f,self.wfile,1024*1024)
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception:self.close_connection=True
server=HTTPServer(('172.16.108.236',0),Handler);server.timeout=5
print(json.dumps(dict(port=server.server_address[1],pid=os.getpid(),start_ticks=Path('/proc/self/stat').read_text().split()[21],expires_seconds=3600)),flush=True)
while time.monotonic()<deadline:server.handle_request()
server.server_close()
