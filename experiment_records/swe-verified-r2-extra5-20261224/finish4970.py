"""Finish the pylint fork with a narrowly scoped check for randomized Python hashes."""
from new_points import *
pattern=re.compile(r"<LinesChunk object for file f1 \(([0-3]), (-?\d+)\)>: \[\1\]")
def normalize(s):
    found=pattern.findall(s)
    if [k for k,v in found]==list('0123') and len({v for k,v in found})==4:
        s=pattern.sub(lambda m:m[0].replace(m[2],'<hash>'),s)
    return strict_listing.normalize(s)
if __name__=='__main__':
    os.umask(0o077)
    require(Path.cwd()==B and not (B/'design.json').exists() and not (B/'point-4970.json').exists(),'already sealed')
    lk=(B/'prepare.lock').open('a')
    fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
    setup()
    case=next(c for c in CASES if c[1]==4970)
    pt,_=st.candidate(case)
    diff=read(B/'points'/pt['prefix_sha256'][:16]/'mismatch.json')
    require(diff['index']==11 and normalize(diff['old'])==normalize(diff['new']) and
            [e['index'] for e in seal.prefix_rows(pt) if e['type']=='tool' and pattern.search(e['output'])]==[11],
            'unexpected mismatch')
    seal.normalized=normalize
    one(case)
    require((B/'point-4970.json').exists(),'failed to verify checkpoint')
