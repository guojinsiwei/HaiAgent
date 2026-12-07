from pathlib import Path
import subprocess,sys,json,uuid,time,concurrent.futures,os,shlex
R=Path(__file__).resolve().parent
SURF='/mnt/data3/surf3/osworld-migration-20261112'
D=SURF+'/webgames-53-20261114'
SP=SURF+'/vab-shard-20261114/school-root/vab-webarena-lite-20261112/.venv/bin/python'
C='/mnt/lizh639/webgames-53-20261114'
CP='/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python'
def ssh(host,cmd,err):
    return subprocess.Popen(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','ServerAliveInterval=25',host,cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf8')
def job(host,method,tid,retry=False):
    path=R/('retry-once' if retry else 'dispatch')/method/('maze-all' if tid=='maze/*' else tid)
    if retry:
        orig=R/'dispatch'/method/path.name/'result.json'
        if not orig.is_file():return
        j=json.loads(orig.read_text())
        if j.get('score') is not None or not j.get('error'):return
    path.parent.mkdir(parents=True,exist_ok=True)
    try:path.mkdir()
    except FileExistsError:return
    (path/'claim.json').write_text(json.dumps({'host':host,'time':time.time()}))
    with (path/'stderr.log').open('ab') as log:
        cube=host!='surf3-new';root=C if cube else D
        env='WG_ATTEMPT=2 ' if retry else ''
        worker=ssh(host,f'{env}{CP if cube else SP} -Bu {root}/worker.py {method} {shlex.quote(tid)}',log)
        meter=None
        try:
            for line in worker.stdout:
                req=json.loads(line)
                if 'result' in req:
                    (path/'result.json').write_text(json.dumps(req['result']));return
                if meter is None:meter=ssh('surf3-new',f'{SP} -Bu {D}/meter.py {method}-{path.name}'+('-retry2' if retry else ''),log)
                meter.stdin.write(line);meter.stdin.flush()
                reply=meter.stdout.readline()
                if not reply:raise RuntimeError('Meter lost')
                worker.stdin.write(reply);worker.stdin.flush()
                with (path/'events.log').open('a') as events:print(time.time(),req['role'],'response' if 'value' in json.loads(reply) else 'error',file=events)
            raise RuntimeError('Worker ended without result')
        except Exception as err:(path/'relay-error.txt').write_text(str(err))
        finally:
            for p in [worker,meter]:
                if p:
                    p.stdin.close()
                    try:p.wait(timeout=30)
                    except subprocess.TimeoutExpired:p.terminate()
def main():
    import queue,threading
    tasks=json.loads((R/'base53.json').read_text())
    if sys.argv[1]=='pilot':
        jobs=[('cubestudio_container','agent-s3','scroll-vertical'),('cubestudio_container2','zh-b','scroll-vertical')]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:list(pool.map(lambda args:job(*args),jobs))
        return
    queues={}
    for method in ['agent-s3','zh-b']:
        q=queues[method]=queue.Queue()
        for row in tasks:
            slug='maze-all' if row['id']=='maze/*' else row['id']
            if not (R/'dispatch'/method/slug).exists():q.put(row['id'])
    def lane(host,method):
        while True:
            try:tid=queues[method].get_nowait()
            except queue.Empty:return
            job(host,method,tid)
    with concurrent.futures.ThreadPoolExecutor(16) as pool:
        work=[pool.submit(lane,h,m) for h,m,count in [('cubestudio_container','agent-s3',3),('cubestudio_container2','zh-b',3),('surf3-new','agent-s3',3),('surf3-new','zh-b',3)] for _ in range(count)]
        for f in work:f.result()
if __name__=='__main__':main()

