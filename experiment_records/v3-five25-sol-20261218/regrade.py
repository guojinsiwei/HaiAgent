"""Only grade isolated byte-for-byte copies of two archived interrupted Delta submissions."""
import os,sys,json,shutil,hashlib,tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
H=Path(__file__).resolve().parent
F=H.parent/'delta-five-20261217'
E=F/'extension'
sys.path[:0]=[str(E),str(F)]
from term import adapter_long as long
from delta2_evo.datasets.build import digest
def read(p):return json.loads(p.read_bytes())
def grade(k):
    src=E/'runs'/k; job=read(src/'parent/job.json'); c=read(src/'assignment.json')
    row=c['row']; t=row['task']; a=src/'parent/audit'; s=src/'parent/scratch/work'
    assert c['label']=='native' and t in ['cs61_fa24_ants','cs61_fa24_scheme'] and row==long._row(t)
    assert read(src/'outcome.json')['status']=='error' and not (a/'official.json').exists()
    assert job['source']==read(a/'pair-identity.json')['source']==read(E/'binding.json')['baseline']
    assert job['experiment']==c['experiment']==read(a/'pair-identity.json')['experiment']
    assert hashlib.sha256(Path(long.__file__).read_bytes()).hexdigest()==read(E/'plans/longcli.json')['cfg']['adapter']
    assert s.resolve()==s and not any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in s.rglob('*'))
    original=long.tree(s)
    ev=list(map(json.loads,(a/'provider-events.jsonl').read_bytes().splitlines()))
    calls=[e for e in ev if e['event']=='request'];paid=[e for e in ev if e['event']=='settlement_accepted']
    assert len(paid)>0 and all(e['requested_model']=='gpt-6.1-terra' for e in calls)
    out=H/'supplement'/k
    if (out/'report.json').exists():return read(out/'report.json')
    with tempfile.TemporaryDirectory(dir=H) as temp:
        d=Path(temp);audit=d/'audit';audit.mkdir();scratch=d/'scratch'
        def archived(spec):
            assert spec['image']==row['image_id'] and spec['workspace']=='/app'
            starter=scratch/'work'
            before=long.tree(starter)
            assert before!=original,'no changes to submission'
            starter.rename(d/'starter')
            shutil.copytree(s,starter,symlinks=True)
            assert long.tree(starter)==original
            return True
        res=long.evaluate(row,job,audit,scratch,archived)
        assert res['id']==row['id'] and res['score'] in (0,1) and long.tree(s)==original
        out.mkdir(parents=True)
        shutil.copytree(audit,out/'audit')
        report=dict(task=t,source=str(src),score=res['score'],submission=original,starter=res['initial_sha'],
          environment=digest(row),grader=read(E/'plans/longcli.json')['cfg']['adapter'],original_status='interrupted',
          calls=len(calls),settled=len(paid),known_tokens=sum(e['tokens'] for e in paid),new_calls=0)
        (out/'report.json').write_text(json.dumps(report,indent=2))
        print(report,flush=True)
if __name__=='__main__':
    os.umask(0o077)
    with ThreadPoolExecutor(2) as pool:list(pool.map(grade,['c1848eeee0715668ef92','4244bd3eab6c30e56a03']))
