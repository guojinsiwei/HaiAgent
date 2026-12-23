"""One isolated read-only container per public check. All mounts and the image
come from the host's solve spec. No model socket, audit, grading data or secrets.
"""
import contextlib, hashlib, json, os, re, socketserver, subprocess as sp, threading, time, uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler
from ..datasets.host import bind, isolated

LIMIT = 512 * 1024
APP_READ = re.compile(r'python(?:3)? /opt/experiment/client\.py --read-only --file (/app/[\w./-]+\.py)')

def command(spec, name, cwd, cmd):
    root = spec['workspace']
    if root not in ('/app','/testbed') or not cmd.strip() or len(cmd)>32000:
        raise ValueError('invalid command')
    if not (cwd==root or cwd.startswith(root+'/')) or '..' in cwd.split('/') or ',' in cwd:
        raise ValueError('invalid workspace')
    original = spec['dockerArgs']
    mounts = []
    for i, arg in enumerate(original):
        if arg == '--mount':
            mount = original[i+1]
            if mount.endswith(',dst='+root):
                mount += ',readonly'
            if not mount.endswith(',readonly'):
                raise ValueError('unexpected writable bind')
            mounts += ['--mount',mount]
    network = 'none'
    argv = ['/bin/bash','--noprofile','--norc','-c',cmd]
    # Only the unmodified read-only client can reach this task's internal world.
    match = APP_READ.fullmatch(cmd.strip()) if root=='/app' else None
    if match and '..' not in match[1].split('/'):
        network = original[original.index('--network')+1]
        if not re.fullmatch(r'delta2-[a-f0-9]{20}',network):
            raise ValueError('unexpected network')
        argv = ['python','-I','/opt/experiment/client.py','--read-only','--file',match[1]]
    return ['docker','run','--pull','never','--init','--name',name,'--rm','--read-only',
            '--network',network,*isolated(),'--tmpfs','/tmp:rw,nosuid,nodev,size=1g,mode=1777',
            '--memory','8g','--cpus','4','-e','PYTHONDONTWRITEBYTECODE=1',
            '-e','PYTEST_ADDOPTS=-p no:cacheprovider --junitxml=/tmp/critic-results.xml',
            '-e','COVERAGE_FILE=/tmp/.coverage','-e','OPENBLAS_NUM_THREADS=1',
            '-e','PATH=/opt/node/bin:/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin',
            *bind(Path.cwd()/'assets/node','/opt/node'),*mounts,'-w',cwd,'--entrypoint',argv[0],spec['image'],*argv[1:]]

def execute(spec,cwd,cmd):
    name='evo-check-'+uuid.uuid4().hex[:16]
    args=command(spec,name,cwd,cmd)
    try:
        p=sp.run(args,stdin=sp.DEVNULL,capture_output=True,timeout=115)
    except sp.TimeoutExpired:
        sp.run(['docker','stop','-t','2',name],capture_output=True,timeout=15)
        raise
    if p.returncode in (125,137,143) or p.returncode<0 or len(p.stdout)+len(p.stderr)>LIMIT:
        raise RuntimeError('review container failure or excess output')
    return dict(code=p.returncode,out=p.stdout.decode(errors='replace'),err=p.stderr.decode(errors='replace'))

class Review(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        start=time.time()
        cmd=''
        try:
            size=int(self.headers['Content-Length'])
            if self.path!='/check' or not 0<size<=131072: raise ValueError('review request')
            args=json.loads(self.rfile.read(size))
            cmd=args['cmd']
            if not isinstance(cmd,str):raise ValueError('bad command')
            result=execute(self.server.spec,args['cwd'],cmd)
        except Exception as e:
            result=dict(code=125,out='',err='HLD read-only runner unavailable: '+type(e).__name__)
        with (self.server.out/'review-execution.jsonl').open('a') as f:
            print(json.dumps(dict(start=start,end=time.time(),code=result['code'],
                 command_sha256=hashlib.sha256(str(cmd).encode()).hexdigest(),
                 image=self.server.spec['image'])),file=f)
        data=json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

@contextlib.contextmanager
def reviewer(spec,directory,out):
    with socketserver.UnixStreamServer(str(directory/'review.sock'),Review) as server:
        server.spec=spec
        server.out=out
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try: yield
        finally: server.shutdown();thread.join()
