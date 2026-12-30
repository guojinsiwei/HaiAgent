"""Stage a three-arm extension from the verified R2 sources. No model calls."""
from pathlib import Path
import os
from pinned import B, ROOT, OLD, prepare, read, save, sha, require, locks
import verify15

dest=ROOT/'swe-verified-r2-extra5-20261224'
source='2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5'

def stage():
    guard=locks()
    p,_=prepare()
    require(p['id']==source and verify15.verify(p)['calls']==15 and read(B/'state.json')['phase']=='complete','parent')
    require(Path.cwd()==B and dest.resolve()==dest and dest.exists() and not (dest/'source.json').exists() and not (dest/'runs').exists(),'unique output required')
    sources={Path(f).name:(B/Path(f).name).read_bytes() for f in p['sources'] if Path(f).parent==Path(B.name)}
    require(all(sha(v)==p['sources'][B.name+'/'+k] for k,v in sources.items()),'runner drift')
    for k in ('decision_feedback.py','managed.py','test_feedback.py'):
        data=(B/'maintenance'/k).read_bytes()
        require(sha(data)==read(B/'maintenance/manifest.json')[k],'feedback drift')
        sources['maintenance/'+k]=data
    def replace(k,old,new):
        require(sources[k].count(old)==1,'source mismatch '+k)
        sources[k]=sources[k].replace(old,new)
    replace('settings200.py',b"'high':1.6",b"'high':1.3")
    replace('conditions.mjs',b"arm === 'high' ? 1.6",b"arm === 'high' ? 1.3")
    replace('preflight.py',b'len(checks)*3',b'len(checks)*len(ARMS)')
    for k in ('test_recovery.py','test_official_client.py','maintenance/test_feedback.py'):
        require(b'1.6' in sources[k],'test profile')
        sources[k]=sources[k].replace(b'1.6',b'1.3')
    tasks=[read(f) for f in sorted(dest.glob('point-*.json'))]
    require(len(tasks)==len({v['task'] for v in tasks})==5 and not {v['task'] for v in p['points']}.intersection(v['task'] for v in tasks),'need five new tasks')
    require(not any((dest/name).exists() for name in sources),'collision')
    for x in tasks:
        raw=dest/'points'/x['id']
        prior=read(raw/'prior.json')
        require(prior['task']==x['task'] and prior['commit']==x['commit'] and prior['score']==0 and
                prior['patch_sha256']==x['patch']==sha((raw/'base.diff').read_bytes()) and
                prior['tests']['FAIL_TO_PASS'][1]>0 and x['origin']['score']==0,'zero required')
    (dest/'maintenance').mkdir(mode=0o700)
    for name,data in sources.items():
        (dest/name).write_bytes(data)
    save(dest/'source.json',dict(parent=source,files={k:sha(v) for k,v in sources.items()}))
    print('Verified five failure checkpoints, staged',len(sources),'files in',dest.name)
if __name__=='__main__':
    os.umask(0o077)
    stage()
