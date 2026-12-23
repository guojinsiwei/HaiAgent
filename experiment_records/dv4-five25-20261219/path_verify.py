"""Verifier-only repair. No solver permissions or official test files change."""
import hashlib,json,os,subprocess,tempfile,sys,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'dr-five25-20261219'
TEST='572e68b2843191d29592faf42a405861b7958d8e894868b74c5a8886b53eb879'
SHELL='a719dbb1ba7ae76df095e9d815941dfa4c55edaf11f173b9c3c3097afa838548'
REF='26f6b85ba478f0c67cd78c25d010608215627e88d8f4af61a718ac6084552183'

def install(adapter):
    tb=adapter._tb
    original=tb._grade
    def grade(row,d,work,logs):
        if row['task']!='path-tracing':
            return original(row,d,work,logs)
        tests=d/'tests'
        adapter.checked(tests/'test_outputs.py',TEST)
        src=adapter.checked(tests/'test.sh',SHELL).decode()
        body=src.split('source $HOME/.local/bin/env',1)[1]
        # Official test creates /jail and calls chroot. Isolate all writes in
        # container memory. Only the test runner gets SYS_CHROOT in its namespace.
        # Never mount host scratch, Docker socket, credentials or writable logs.
        with tempfile.TemporaryDirectory() as td:
            srcdir=Path(td)/'input'
            srcdir.mkdir()
            wheels=Path(td)/'wheels'
            wheels.mkdir()
            for file in adapter.WHEELS.glob('*.whl'):
                shutil.copyfile(file,wheels/file.name)
                (wheels/file.name).chmod(0o444)
            wheels.chmod(0o755)
            if (work/'image.c').is_file():
                assert not (work/'image.c').is_symlink()
                shutil.copyfile(work/'image.c',srcdir/'image.c')
                (srcdir/'image.c').chmod(0o444)
            assert (work/'image.ppm').is_file() and not (work/'image.ppm').is_symlink()
            adapter.checked(work/'image.ppm',REF)
            shutil.copyfile(work/'image.ppm',srcdir/'image.ppm')
            (srcdir/'image.ppm').chmod(0o444)
            srcdir.chmod(0o755)
            cmd=['docker','run','--rm','--pull','never','--network','none','--read-only',
                 '--user','0:0','--cap-drop','ALL','--cap-add','SYS_CHROOT',
                 '--security-opt','no-new-privileges','--pids-limit','256','--memory','6g','--cpus','3',
                 '--tmpfs','/app:rw,nosuid,nodev,noexec,size=128m','--tmpfs','/jail:rw,nosuid,nodev,exec,size=256m',
                 '--tmpfs','/tmp:rw,nosuid,nodev,exec,size=900m','--tmpfs','/logs/verifier:rw,nosuid,nodev,noexec,size=32m',
                 '-e','HOME=/tmp','-e','PYTHONDONTWRITEBYTECODE=1','-e','TEST_DIR=/tests','-w','/app',
                 *tb.bind(tests,'/tests'),*tb.bind(srcdir,'/input'),
                 *adapter._bind(wheels,'/wheels'),*tb.bind(tb.HERE/'py313','/usr/local'),
                 '-e','LD_LIBRARY_PATH=/usr/local/lib:/usr/local/aux',*tb.bind(tb.HERE/'uvbin','/opt/uv')]
            script="""cp /input/* /app/ || exit 71
export PATH=/opt/uv:$PATH UV_OFFLINE=1 UV_NO_INDEX=1 UV_FIND_LINKS=/wheels UV_PYTHON_DOWNLOADS=never
{
"""+body+"""
} >&2
cat /logs/verifier/reward.txt /logs/verifier/ctrf.json
"""
            cmd.extend([row['image_id'],'timeout',str(row['grade_timeout']),'bash','-c',script])
            with (logs.parent/'grading.log').open('xb') as stream:
                res=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=stream,timeout=row['grade_timeout']+60)
        tb.require(res.returncode==0 and b'\n' in res.stdout,'verifier did not complete')
        reward,ctrf=res.stdout.split(b'\n',1)
        data=json.loads(ctrf)['results']
        summary=data['summary']
        assert summary['tests']==5 and summary['passed']+summary['failed']==5
        assert reward in (b'0',b'1') and int(reward)==int(summary['failed']==0)
        if any(marker in ctrf for marker in [b'chroot: cannot change root',b"cannot create regular file '/jail",b'Permission denied']):
            raise RuntimeError('official run has a filesystem or isolation failure')
        (logs/'reward.txt').write_bytes(reward+b'\n')
        (logs/'ctrf.json').write_bytes(ctrf)
        return dict(score=int(reward),tests=summary)
    tb._grade=grade

if __name__=='__main__':
    sys.path[:0]=[str(OLD/'five'),str(OLD)]
    import tbnew.adapter as ad
    install(ad)
    campaign=json.loads((OLD/'five/checked.json').read_bytes())
    jobs=[j for j in campaign['jobs'] if j['row']['task']=='path-tracing']
    assert len(jobs)==2
    for c in jobs:
        dest=HERE/'artifact-review-v2'/c['label']
        if (dest/'result.json').exists():
            print((dest/'result.json').read_text());continue
        row=c['row']
        assert row==ad._row('tb21','path-tracing')
        logs=dest/'verifier'
        logs.mkdir(parents=True,exist_ok=True)
        work=OLD/'five/runs'/c['job']/'parent/scratch/grade'
        res=ad._tb._grade(row,ad._tb.TB/'path-tracing',work,logs)
        res.update(job=c['job'],source=hashlib.sha256((work/'image.c').read_bytes()).hexdigest(),test=TEST)
        (dest/'result.json').write_text(json.dumps(res))
        print(c['label'],res,flush=True)
