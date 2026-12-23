"""Isolate testbed directory metadata from pytest-7324 receipt checking."""
import fcntl, re
import strict_points as base
from strict_points import B, rp, seal, read, save, require, sha, serial, now

def normalize(s):
    # Only the block total and mtime of the parent + .git in an ls -la.
    # File names, sizes, code, test numbers and the original model input stay unchanged.
    if s.startswith('total ') and '\n' in s and re.search(r'(?m)^d.+ \.git$',s):
        s=re.sub(r'\Atotal \d+\n','total <blocks>\n',s)
        s=re.sub(r'(?m)^(d[rwx-]{9}\s+\d+\s+\w+\s+\w+\s+\d+\s+)[A-Z][a-z]{2}\s+\d+\s+\d\d:\d\d (\.\.|\.git)$',
                 r'\1<mtime> \2',s)
    return original(s)

original=seal.normalized
def run():
    lock=(B/'listing.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not (B/'design.json').exists(),'frozen')
    rp.LIMIT=250
    seal.B=B
    case=next(c for c in base.CASES if c[1]==7324)
    pt,_=base.candidate(case)
    rows=seal.prefix_rows(pt)
    x,=[e for e in rows if e['type']=='tool' and normalize(e['output'])!=original(e['output'])]
    require(x['index']==3 and x['command']=='cd /testbed && ls -la && git remote -v','unexpected listing')
    seal.normalized=normalize
    try:
        point=base.build(case)
        result=dict(ok=True,point=point)
    except Exception as e:result=dict(ok=False,error=str(e)[:128])
    save(B/'listing.json',dict(at=now(),case=case,script=sha((base.ROOT/'strict_listing.py').read_bytes()),
                               policy='ls -la blocks and parent/.git timestamps only',**result))
    print(result.get('error','accepted'))
if __name__=='__main__':run()
