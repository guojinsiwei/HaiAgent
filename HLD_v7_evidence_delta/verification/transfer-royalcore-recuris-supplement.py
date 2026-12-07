"""Transfer public frozen TB2 resources to the surf3 Recuris supplement."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

SSH=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes']
SOURCE=['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236']
DESTINATION=['surf3-new']
WZ7=['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.156.27']
SOURCE_HOME='/mnt/sdb/home/lizh639'
DEST='/mnt/data3/surf3/tb2-delta-recuris-paired36-relaycore-20261206-surf3-royalcore-recuris'
WZDEST='/data/share/lizh639/tb2-delta-recuris-paired36-relaycore-20261206-wz7-royalcore-recuris'
TEMPLATE='/mnt/data3/surf3/tb2-delta-recuris-paired36-relaycore-20261206-surf3-tail-fix2'
PREFIX='tb2-paired36-frozen.local/task/'


def stream(sender, receiver, source=SOURCE, destination=DESTINATION):
    with subprocess.Popen([*SSH,*source,sender],stdout=subprocess.PIPE) as upstream:
        try:
            with subprocess.Popen([*SSH,*destination,receiver],stdin=upstream.stdout) as downstream:
                upstream.stdout.close()
                right=downstream.wait()
        finally:
            if not upstream.stdout.closed:
                upstream.stdout.close()
        left=upstream.wait()
    assert (left,right)==(0,0),(left,right)


def plan():
    path=Path(__file__).with_name('royalcore-recuris-supplement-plan.json')
    items=json.loads(path.read_text(encoding='utf-8'))['items']
    for row in items:
        assert re.fullmatch(r'[a-z0-9][a-z0-9.-]+',row['task'])
        assert re.fullmatch(r'tb2-evidence-delta-relaycore-94a507f7cd4e-[a-z0-9-]+',row['source'])
        assert row['image']=='alexgshaw/'+row['task']+':20251031'
    return items


def pack(items, mode, wz=False):
    argv=['tar','-cf','-']
    for row in items:
        task=row['task']
        argv+=['-C',SOURCE_HOME+'/'+row['source']]
        if mode=='metadata':
            argv+=['dependencies/official/tasks/'+task,'environment-locks/'+task+'.json',
                   'image-cache/'+task+'/ready.json','dependency-cache/'+task+'/ready.json']
        else:
            argv+=['dependency-cache/'+task+'/dependencies.tar']
    assert items
    marker=mode+'-complete'
    source='set -o pipefail; '+shlex.join(argv)+' | gzip -1'
    root=WZDEST if wz else DEST
    receiving=f'umask 027; mkdir -p {root}/incoming && tar --no-same-owner -xzf - -C {root}/incoming && touch {root}/{marker}'
    stream(source,receiving,destination=WZ7 if wz else DESTINATION)


def image_transfer(items, destination=DESTINATION):
    if not items:
        return
    commands=[]
    aliases=[]
    for row in items:
        alias=PREFIX+row['task']+':20251031'
        commands.append(shlex.join(['docker','image','tag',row['image'],alias]))
        aliases.append(alias)
    commands.append(shlex.join(['docker','image','save',*aliases])+' | gzip -1')
    stream('set -o pipefail; '+' && '.join(commands),'docker image load',destination=destination)


def wz_runtime():
    names="""python3 -c "import json; print(chr(10).join(json.load(open('ready.json'))['files']))" """
    sender=f'set -o pipefail; cd {TEMPLATE} && {names} | tar -cf - -T - ready.json smoke/result.json dependencies/network_proxy.py | gzip -1'
    receiver=f'umask 027; mkdir -p {WZDEST}/template && tar --no-same-owner -xzf - -C {WZDEST}/template && touch {WZDEST}/template-complete'
    stream(sender,receiver,source=DESTINATION,destination=WZ7)


def wz_host_python():
    source=SOURCE_HOME+'/tb4-kz-ec3-bounded10-20261016'
    sender=f'set -o pipefail; tar -cf - -C {source} venv | gzip -1'
    receiver=f'umask 027; mkdir -p {WZDEST}/template && tar --no-same-owner -xzf - -C {WZDEST}/template && touch {WZDEST}/host-venv-complete'
    stream(sender,receiver,destination=WZ7)


def wz_credential():
    key='relaycore-dpsk-236-20261205.key'
    folder='.config/hld-benchmark-credentials'
    sender=f'test "$(stat -c %a ~/{folder}/{key})" = 600 && cat ~/{folder}/{key}'
    receiver=(f'umask 077 && mkdir -p ~/{folder} && test ! -e ~/{folder}/{key} && '
              f'tmp=$(mktemp ~/{folder}/.tb2-wz7.XXXXXX) && cat >"$tmp" && '
              f'test "$(wc -c <"$tmp")" -ge 20 && ln "$tmp" ~/{folder}/{key} && unlink "$tmp"')
    stream(sender,receiver,destination=WZ7)


def wz_gpt_credential():
    origin='/mnt/data3/surf3/gemini-gpt-3x5-20261114/private/gpt'
    folder='.config/hld-benchmark-credentials'
    target=f'~/{folder}/relaycore-gpt-recuris.key'
    sender=f'test -O {origin} && test "$(stat -c %a {origin})" = 600 && cat {origin}'
    receiver=(f'umask 077 && mkdir -p ~/{folder} && test -O ~/{folder} && test ! -e {target} && '
              f'tmp=$(mktemp ~/{folder}/.recuris-gpt.XXXXXX) && trap \'unlink "$tmp"\' EXIT && '
              'cat >"$tmp" && test "$(wc -c <"$tmp")" -ge 20 && grep -q "^sk-" "$tmp" && '
              f'ln "$tmp" {target}')
    stream(sender,receiver,source=DESTINATION,destination=WZ7)


if __name__=='__main__':
    items=plan()
    mode=sys.argv[1]
    if mode=='metadata':
        pack(items,mode)
    elif mode=='cache-first':
        pack([r for r in items if r['localImage'] and r['cache_bytes']<1024**3],mode)
    elif mode=='cache-rest':
        pack([r for r in items if not r['localImage'] and r['cache_bytes']<1024**3],mode)
    elif mode=='cache-big':
        pack([r for r in items if r['cache_bytes']>=1024**3],mode)
    elif mode=='images':
        image_transfer([r for r in items if not r['localImage']])
    elif mode in ('wz-metadata','wz-cache','wz-images'):
        target=json.loads(Path(__file__).with_name('royalcore-recuris-supplement-partition.json').read_text(encoding='utf-8'))['wz7']
        subset=[r for r in items if r['task'] in target]
        assert len(subset)==len(target)
        if mode=='wz-images':
            if len(sys.argv)>2:
                requested=set(sys.argv[2:])
                subset=[r for r in subset if r['task'] in requested]
                assert len(subset)==len(requested)
            image_transfer(subset,WZ7)
        else:
            pack(subset,'metadata' if mode=='wz-metadata' else 'cache-rest',wz=True)
    elif mode=='wz-runtime':
        wz_runtime()
    elif mode=='wz-host-python':
        wz_host_python()
    elif mode=='wz-credential':
        wz_credential()
    elif mode=='wz-gpt-credential':
        wz_gpt_credential()
    else:
        raise ValueError(mode)
    print(mode,'complete',flush=True)
