"""Run original graders on unmodified public inputs without model calls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import sys
import traceback
from delta2_evo.datasets.host import bind,docker
from longnew import adapter as m


def verify(row):
    task = row['task']
    dst = out/task
    dst.mkdir()
    try:
        def probe(spec):
            cmd = ('test "$(id -u)" != 0; test -s EVO_TASK.md; test -s INSTRUCTION.md; '
                   'test -w /app; test ! -e /tests; test ! -e /run-tests.sh; '
                   'test ! -e /app/tests; /opt/node/bin/node --version; ')
            if task.startswith('61810_'):
                cmd += 'qemu-system-riscv64 --version; riscv64-linux-gnu-gcc --version; '
            output = docker('run','--pull','never','--rm','--read-only',
                            '--tmpfs','/tmp:rw,nosuid,nodev,size=512m,mode=1777',
                            *spec['dockerArgs'],*bind(Path('assets/node').resolve(),'/opt/node'),
                            spec['image'],'bash','-ec',cmd)
            (dst/'probe.log').write_bytes(output)
            return True
        result = m.evaluate(row,dict(task=row['id'],experiment='offline-no-model',benchmark='longcli'),
                            dst/'audit',dst/'scratch',probe)
        assert result['score']==0 and result['f2p']['is_pass']==0 and result['p2p']['score']==1
        n = len(result['p2p']['tests'])
        assert n == m.PROTECTED[task],(n,m.PROTECTED[task])
        raw = (dst/'audit/verifier/f2p_output.txt').read_text(errors='replace')
        if task.startswith('61810_'):
            assert re.search(r'Score:\s*\d+\s*/\s*\d+',raw)
        else:
            assert re.search(r'\d+ tests failed out of [1-9]\d*',raw)
        (dst/'verified.json').write_text(json.dumps(dict(result=result,row=row,model_calls=0),indent=2))
        print(task,'confirmed',result['f2p'],n,flush=True)
        return True
    except Exception:
        (dst/'error.log').write_text(traceback.format_exc())
        print(task,traceback.format_exc(),flush=True)
        return False


if __name__=='__main__':
    name = sys.argv[1]
    assert re.fullmatch('smoke[0-9]+',name)
    out = m.HERE/name
    out.mkdir()
    rows = m.catalog('longcli')
    assert len(rows)==5
    with ThreadPoolExecutor(5) as pool:
        passed = list(pool.map(verify,rows))
    assert all(passed) and m.catalog('longcli')==rows
    with (m.HERE/'rows.json').open('x') as f:
        json.dump(rows,f,indent=2)
    print('Verified',len(rows),'unique tasks, zero model calls')
