"""Stream sealed TB2 assets between the two SSH hosts without a local archive."""
import subprocess
import sys

SSH = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '-o',
       'StrictHostKeyChecking=yes']
SOURCE = ['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236']
DESTINATION = ['surf3-new']
PARENT = '/mnt/sdb/home/lizh639'
NAME = 'tb2-delta-recuris-paired36-relaycore-20261206'
BASE = PARENT+'/'+NAME
TARGET = '/mnt/data3/surf3/'+NAME+'-surf3'
VENV = PARENT+'/tb4-kz-ec3-bounded10-20261016'
FIRST = ('adaptive-rejection-sampler', 'pytorch-model-cli', 'build-pov-ray', 'circuit-fibsqrt',
         'compile-compcert', 'make-mips-interpreter', 'merge-diff-arc-agi-task', 'query-optimize')
IMAGE_NAMES = (*FIRST, 'configure-git-webserver', 'qemu-alpine-ssh', 'regex-chess', 'train-fasttext',
               'custom-memory-heap-crash', 'torch-pipeline-parallelism')


def stream(command, receive):
    source = subprocess.Popen([*SSH, *SOURCE, command], stdout=subprocess.PIPE)
    try:
        destination = subprocess.Popen([*SSH, *DESTINATION, receive], stdin=source.stdout)
        source.stdout.close()
        status = destination.wait()
    finally:
        if source.stdout and not source.stdout.closed:
            source.stdout.close()
    upstream = source.wait()
    if upstream or status:
        raise RuntimeError(f'Transfer failed. Sender={upstream}, receiver={status}')


def transfer(mode):
    receive = f'umask 027 && mkdir -p {TARGET}/incoming && tar --no-same-owner -xf - -C {TARGET}/incoming'
    if mode == 'core':
        # List only sealed runtime files, the published task manifests, and the new campaign data.
        core = (
            'cd '+BASE+' && python3 -c "import json; print(chr(10).join(json.load(open(\'ready.json\'))[\'files\']))"'
            ' | tar -cf - -T - ready.json dependencies image-cache environment-locks smoke'
            ' -C '+VENV+' venv'
            ' -C '+PARENT+' '+NAME+'-engineering-solver/hld-new.tar.gz'
            ' '+NAME+'-engineering-solver/recuris.tar.gz'
            ' '+NAME+'-engineering-solver/protocol.json'
            ' '+NAME+'-engineering-verifier/verifier_setup.py'
            ' '+NAME+'-engineering-verifier/pytorch-verifier-debs.tar'
            ' '+NAME+'-engineering-verifier/verifier-apt-local-path-fix/NATIVE-VERIFIED.json'
        )
        stream(core, receive)
    elif mode == 'cache-first':
        stream(f'tar -cf - -C {BASE} '+' '.join('dependency-cache/'+task for task in FIRST),receive)
    elif mode == 'cache-rest':
        excluded=' '.join(f'--exclude=dependency-cache/{task}' for task in FIRST)
        stream(f'tar -cf - -C {BASE} {excluded} dependency-cache',receive)
    elif mode in ('images-first','images-rest'):
        tasks=FIRST if mode=='images-first' else tuple(t for t in IMAGE_NAMES if t not in FIRST)
        images=' '.join('alexgshaw/'+task+':20251031' for task in tasks)
        if mode=='images-rest':
            prefix='tb2-paired36-frozen.local/task/'
            aliases=' '.join(prefix+task+':20251031' for task in tasks)
            tag=' && '.join('docker image tag alexgshaw/'+task+':20251031 '+prefix+task+':20251031' for task in tasks)
            stream('set -o pipefail; '+tag+' && docker image save '+aliases+' | gzip -1','docker image load')
        else:
            stream('set -o pipefail; docker image save '+images+' | gzip -1', 'docker image load')
    elif mode == 'credential':
        key='relaycore-dpsk-236-20261205.key'
        home_dir='.config/hld-benchmark-credentials'
        stream(f'test "$(stat -c %a ~/{home_dir}/{key})" = 600 && cat ~/{home_dir}/{key}',
               f'umask 077 && mkdir -p ~/{home_dir} && test ! -e ~/{home_dir}/{key} && '
               f'tmp=$(mktemp ~/{home_dir}/.tb2-surf3.XXXXXX) && cat >"$tmp" && '
               f'test "$(wc -c <"$tmp")" -ge 20 && ln "$tmp" ~/{home_dir}/{key} && unlink "$tmp"')
    elif mode == 'glibc-wheel':
        name='cryptography-50.0.2-cp311-abi3-manylinux_2_28_x86_64.whl'
        stream(f'tar -cf - -C {BASE}/surf3-migration {name}',
               f'umask 027 && mkdir -p {TARGET}/compat-wheels && '
               f'tar --no-same-owner -xf - -C {TARGET}/compat-wheels')
    else:
        raise ValueError(mode)
    print(mode,'complete',flush=True)


if __name__=='__main__':
    transfer(sys.argv[1])
