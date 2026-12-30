"""Verify both checkouts and the frozen parent, then archive the new tag once."""
from pathlib import Path
import hashlib, json, subprocess, sys
R=Path(__file__).resolve().parent
old=R.parent/'delta-v4d-lite-20261227'
sys.path.insert(0,str(R.parent/'delta-v4d-20261227'))
import freeze
freeze.R=R
W=freeze.W
new=W/'Delta_v4D_Flow'
def git(*args):
    return subprocess.check_output(['git','-C',str(new),*args]).decode().strip()
def verify(tag,root):
    files=freeze.inventory(root)
    tracked={}
    for rec in git('ls-tree','-r',tag).splitlines():
        info,filename=rec.split('\t',1)
        data=(root/filename).read_bytes()
        blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        assert blob==info.split()[2],filename
        tracked[filename]=freeze.sha(data)
    assert files==tracked
    print(tag,git('rev-parse',tag),len(tracked),'tracked files')
    return files
parent=verify('delta-v4d-lite-rc1',W/'Delta_v4D_Lite')
ref=json.loads((old/'delta-v4d-lite-rc1.json').read_bytes())
assert parent==ref['files'] and ref['sha256']==freeze.sha((old/ref['archive']).read_bytes())
freeze.verifyzip(old/ref['archive'],parent)
assert git('rev-parse','HEAD^')==git('rev-parse','delta-v4d-lite-rc1')
tag='delta-v4d-flow-rc1'
assert git('rev-parse','HEAD')==git('rev-parse',tag)
candidate=verify(tag,new)
assert {k for k in candidate if k.startswith('src/') and candidate[k]!=parent.get(k)}=={'src/'+m+'.mjs' for m in ['advisory','evidence-delivery','full-integration','panel-updates','plugin','receipt-history','semantic-planner','solver-flow']}
freeze.snapshot(new,tag,candidate)
