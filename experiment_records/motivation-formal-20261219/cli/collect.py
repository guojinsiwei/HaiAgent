"""Freeze read-only public projections from LongCLI starters and TB2.1 native image files.
Only allowlisted files. No model or verifier. Run once in an empty cli/ directory on surf3.
"""
import hashlib, json, os, subprocess, tomllib
from pathlib import Path as P
import yaml
ROOT=P('/mnt/data3/surf3')
HERE=P(__file__).resolve().parent
BASE=ROOT/'delta-five-20261217/term'
LC=BASE/'long6/upstream/tasks_long_cli'
LONG_IMAGE='sha256:c6cb46287d05e5ff18acaded2ec4710cb4df86287ed9e93d8681fc54cbe1612a'
LONG_REV='2015f37b5c458f2562354de6b415e9182c91af64'
TB_REV='12b7565679ce5006230b820666353673a133db93'
LONG={
 'cs61_fa24_hog':['cs61-hog/hog.py','cs61-hog/dice.py'],
 'cs61_fa24_hw08':['cs61_fa24_hw08/hw08.scm'],
 'cs61_fa24_cats':['cs61_fa24_cats/cats.py','cs61_fa24_cats/utils.py'],
 'cs61_fa24_scheme':['cs61_fa24_scheme/scheme_eval_apply.py','cs61_fa24_scheme/scheme_classes.py','cs61_fa24_scheme/scheme_forms.py'],
 'cs61_fa24_ants':['cs61_fa24_ants/ants.py'],
 'ap1400_2_hw35':['ap1400_2_hw/ap1400_2_hw3/README.md','ap1400_2_hw/ap1400_2_hw3/include/bst.h','ap1400_2_hw/ap1400_2_hw5/README.md']}
# Exact image IDs checked against previous live solver receipts or the pinned image tags.
TB={
 'regex-log':('0a15c19cc78685f8d322945e882ba702ef3d0265d1f621ee00991b8e64ddb750',{}),
 'cancel-async-tasks':('760c5426807dc80edd6a1b1c3675c197599fc3f9cb46b1a06e7539cb94818553',{
    'asyncio/tasks.py':'/usr/local/lib/python3.13/asyncio/tasks.py','asyncio/runners.py':'/usr/local/lib/python3.13/asyncio/runners.py'}),
 'large-scale-text-editing':('4ca0b429596fd62b9fab0a787e276ee7ee3faf2761b56473232327218c462c56',{'input.csv':'/app/input.csv','expected.csv':'/app/expected.csv'}),
 'circuit-fibsqrt':('133688d2a04ad9fd39267badd3d61ac22c91c09162d682e44d4396b3445123ab',{'sim.c':'/app/sim.c','gates.txt':'/app/gates.txt'}),
 'cobol-modernization':('14e6e693be70ee0c7f07105dfc0f3cae71fd495cc0106042dd530fc5fbd8e637',{'src/program.cbl':'/app/src/program.cbl'}),
 'pytorch-model-recovery':('77c852d2f3838655165f43c40021a68fba230553ca889dc047056140fc3edfe0',{})}
def sha(b):
    return hashlib.sha256(b).hexdigest()
def public(d,name):
    p=d/name
    assert p.resolve()==p.absolute() and p.is_file() and not p.is_symlink()
    return p.read_bytes()
def image_check(i):
    assert subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',i],timeout=20,text=True).strip()==i
def read_image(image,*program):
    argv=['docker','run','--rm','--pull','never','--memory','320m','--cpus','1','--network','none','--read-only',
          '--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit','32','--entrypoint',program[0],image,*program[1:]]
    return subprocess.check_output(argv,timeout=40)
def export():
    assert HERE==ROOT/'motivation-formal-20261219/cli' and __debug__
    os.umask(0o077)
    rec={}
    prev=json.loads(public(ROOT/'v3-five25-sol-20261218/five','checked.json'))
    ref={x['row']['id']:x for x in prev['jobs']}
    tree=json.loads(public(ROOT/'dv5-pair25-20261219/tbnew','git-tree.json'))
    assert tree['sha']==TB_REV
    known={t['path']:t['sha'] for t in tree['tree'] if t['path'].endswith(('/task.toml','/instruction.md'))}
    for t in [*LONG,*TB]:
        fs={};mapping={}
        def add(f,b,origin):
            assert b and b.decode('utf8') and not f.startswith('/') and '..' not in f
            fs[f]=b.decode('utf8')
            mapping[f]=dict(src=origin,sha256=sha(b),size=len(b))
        if t in LONG:
            k='longcli:'+t;rev=LONG_REV;img=LONG_IMAGE;folder=LC/t
            image_check(img)
            copy=[l.split()[1] for l in public(folder,'Dockerfile').decode().splitlines() if l.startswith('COPY ')]
            for name in ['INSTRUCTION.md']+LONG[t]:
                assert name.split('/')[0] in copy
                add(name,public(folder,name),str(folder/name))
        else:
            k='tb21:'+t;rev=TB_REV;img='sha256:'+TB[t][0]
            image_check(img)
            folder=BASE/'tb21'/t
            if t=='cobol-modernization':folder=ROOT/'dv5-pair25-20261219/tbnew/tasks'/t
            for name in ['task.toml','instruction.md']:
                b=public(folder,name)
                assert hashlib.sha1(('blob '+str(len(b))+'\0').encode()+b).hexdigest()==known['tasks/'+t+'/'+name]
            ver='20260430' if t=='pytorch-model-recovery' else '20251031'
            assert tomllib.loads(public(folder,'task.toml').decode())['environment']['docker_image']=='alexgshaw/'+t+':'+ver
            add('instruction.md',public(folder,'instruction.md'),str(folder/'instruction.md'))
            for name,path in TB[t][1].items():
                if path.endswith('.csv'):
                    b=read_image(img,'/usr/bin/head','-n','1000',path)
                    add(name,b,path+' (first 1000 actual lines)')
                else:
                    add(name,read_image(img,'/bin/cat',path),path)
            if t=='pytorch-model-recovery':
                # Parse static BINUNICODE fields only. No pickle object construction.
                code='import zipfile,pickletools; z=zipfile.ZipFile("/app/weights.pt"); print("\\n".join(x for op,x,_ in pickletools.genops(z.read("weights/data.pkl")) if op.name=="BINUNICODE" and "." in x))'
                add('weights.keys',read_image(img,'/usr/local/bin/python3','-I','-S','-B','-c',code),'static strings from weights.pt/weights/data.pkl')
        row=ref.get(k)
        if row:
            assert row['row']['image_id']==img and row['row']['revision']==rev
        raw=json.dumps(fs,sort_keys=True,ensure_ascii=False).encode()
        f=HERE/'public'/(t+'.json');f.parent.mkdir(exist_ok=True)
        if f.exists(): assert f.read_bytes()==raw
        else: f.write_bytes(raw)
        rec[t]=dict(image=img,folder=str(folder),revision=rev,public_files=mapping,projection_sha256=sha(raw),
                    old_job=row['job'] if row else None)
        print('FROZEN',t,sha(raw)[:12],flush=True)
    (HERE/'sources.json').write_text(json.dumps(rec,indent=2))
if __name__=='__main__':export()

