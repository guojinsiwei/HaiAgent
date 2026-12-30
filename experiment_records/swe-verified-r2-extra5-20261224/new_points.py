"""Build five additional SWE failure forks from signed baseline receipts only, offline."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import fcntl,os,shutil,sys,traceback,re
import strict_points as st,strict_listing
import roll_seal as seal,roll_points as rp,env_swe
from wire import ROOT,read,save,sha,serial,now
from roll_seal import require
B=ROOT/'swe-verified-r2-extra5-20261224'
ORIGINAL=st.B
CASES=[
 (0,5840,1,'regression','The conftest lookup edit leaves eight failures in conftest and plugin-manager tests.',
   [(33,'src/_pytest/config','patched'),(34,'testing/test_conftest','8 failed, 68 passed')]),
 (2,4661,1,'diagnostic_gap','Runtime uses .pylint.d under a temporary HOME, contrary to the XDG data directory. A platformdirs probe exposes the competing destination.',
   [(6,'PYLINTHOME',r'\.pylint\.d'),(14,'HOME',r'\.pylint\.d'),(15,'platformdirs',r'\.local/share/pylint')]),
 (2,7205,2,'partial_repair','The first edit broke nine fixture-rendering checks. The follow-up bytes-specific edit is present but has not been validated.',
   [(5,'test_setuponly','9 failed, 16 passed'),(7,'setuponly.py',r'isinstance\(param, bytes\)')]),
 (0,4970,1,'nonreproduction','Duplicate inputs with a threshold of zero do not reproduce the report, using both the option and an rcfile. The agent still has to distinguish disabling detection from returning no matches.',
   [(6,'/tmp/repro','10.00/10'),(7,'min-similarity-lines','10.00/10'),(9,'min_lines=0',r'\[\]'),(12,'--rcfile','EXIT=0')]),
 next(c for c in st.CASES if c[1]==20438)]
MASK=['--tmpfs','/opt/miniconda3/pkgs:ro,noexec,nosuid,nodev,size=1m']
def setup():
    rp.LIMIT=250
    st.B=seal.B=B
    env_swe.FLAGS=[*env_swe.FLAGS,*MASK]
    seal.FLAGS=[*seal.FLAGS,*MASK]
    seal.normalized=strict_listing.normalize
def one(case):
    try:
        proposal,proof=st.candidate(case)
        pid=proposal['prefix_sha256'][:16]
        rows=seal.prefix_rows(proposal)
        require(b'/opt/miniconda3/pkgs' not in serial(rows),'past cache exposure')
        before=ORIGINAL/'points'/pid
        d=B/'points'/pid
        if case[1]==20438 and (before/'ready.json').exists():
            d.mkdir(parents=True,exist_ok=True)
            for name in ('ready.json','prior.json','prefix.json','tmp.tar','base.diff'):
                if not (d/name).exists():shutil.copyfile(before/name,d/name)
                require(sha((before/name).read_bytes())==sha((d/name).read_bytes()),'prior seal changed')
        print('replay',case[1],pid,proposal['cut'],flush=True)
        pt=st.build(case)
        require(pt['origin']==proof and pt['origin']['score']==pt['pre_score']==0,'origin or current score')
        require(all(b'/opt/miniconda3/pkgs' not in (d/f).read_bytes() for f in ('base.diff','prefix.json','tmp.tar')),'prior exposure')
        save(B/('point-'+str(case[1])+'.json'),pt)
        print('ready',pt['task'],pt['cut'],pt['receipts'],flush=True)
    except Exception as e:
        print('excluded',case[1],str(e)[:280],flush=True)
        traceback.print_exc()
if __name__=='__main__':
    os.umask(0o077)
    require(B.resolve()==Path.cwd() and not (B/'design.json').exists(),'not editable')
    lk=(B/'prepare.lock').open('a')
    fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
    setup()
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one,[c for c in CASES if not (B/('point-'+str(c[1])+'.json')).exists()]))
