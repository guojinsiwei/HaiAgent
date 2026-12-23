from pathlib import Path as P
import os
b=P(__file__).resolve().parent.parent
for path in ('paired-five25-repair-20261218','v2-fixed-five25-sol-20261218'):
    d=b/path
    p=d/'five/HOLD';q=d/'HOLD'
    assert not q.exists() and p.is_file() and not p.is_symlink() and p.read_text()=='transfer:five25-api16-20261218'
    assert '[H,L,old]' in (d/'lane.py').read_text()
    os.link(p,q)
    assert p.samefile(q)
    p.unlink()
    print('scheduler handoff',path)
