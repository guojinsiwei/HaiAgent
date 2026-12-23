"""Create one new trial from immutable R5.1 inputs. Never resume or replace a run."""
import hashlib,json,os,shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parent
OLD=Path('/mnt/data3/surf3/swev-delta-r51-20261215')
EID='cf948b2cf2180056c1b6ab532b3fe42c6950f915ca3da5b2fb65e2e672ba2f10'
TASK='pylint-dev__pylint-7080'
SHA='2636a89ba7c932b81ddab50618a0902fdfd83e679a5ba1f94ade41c137a78223'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def sub(s,a,b):
    if s.count(a)!=1:raise ValueError(a)
    return s.replace(a,b)
def adapt_guard(s):
    s=sub(s,"'./stream.mjs'","'./pair-stream.mjs'")
    return sub(s,'tool_issue:result?.toolIssue??undefined,','tool_issue:result?.toolIssue??undefined, tool_alignment:result?.alignment??undefined,')
def prepare():
    if ROOT!=OLD.with_name('swev-delta-r51-7080-20261215') or Path.cwd()!=ROOT or (ROOT/'runs').exists() or (ROOT/'dispatch.pid').exists():raise ValueError('wrong root or launched')
    p=read(OLD/'protocol.json')
    if p.pop('experiment')!=EID or hashlib.sha256(json.dumps(p,sort_keys=True,separators=(',',':')).encode()).hexdigest()!=EID:raise ValueError('protocol')
    d=OLD/'runs'/TASK/'delta'
    job=read(d/'job.json')
    if read(OLD/'dispatch.json')['status']!='finished' or (OLD/'HOLD').exists() or (ROOT/'HOLD').exists():raise ValueError('not released')
    if (job['experiment']!=EID or read(d/'phase.json')['phase']!='interrupted' or (d/'audit'/'official.json').exists() or 
        read(d/'audit'/'provider-stop.json')!={'kind':'protocol','reason':'invalid_gpt_tool_arguments'}):raise ValueError('ineligible')
    [row]=[r for r in read(OLD/'summary.json')['rows'] if r['task']==TASK]
    if row['score']!=None or not row['reconciled'] or row['requests']!=row['settled'] or row['ledger_issues'] or row['journal_issues']:raise ValueError('old ledger')
    old_replies=[json.loads(l) for l in (d/'audit'/'gpt-settlement.jsonl').read_text().splitlines()]
    if not all(r.get('tool_issue',{}).get('issues')==['terminal_index_mismatch'] for r in old_replies[-2:]):raise ValueError('different incident')
    if sha(ROOT/'pair-stream.mjs')!=SHA:raise ValueError('unexpected stream')
    for n,h in p['hashes'].items():
        if sha(OLD/n)!=h:raise ValueError(n)
    for n in ('assets','venv','parser'):
        path=ROOT/n
        if path.is_symlink() and path.resolve()==(OLD/n).resolve():continue
        path.symlink_to((OLD/n).resolve(strict=True),target_is_directory=True)
    for n in ('delta2_evo','frozen_delta'):
        shutil.copytree(OLD/n,ROOT/n,ignore=shutil.ignore_patterns('__pycache__','*.pyc'),dirs_exist_ok=True)
    for n in ('baseline','prep'):
        shutil.copytree(OLD/n/TASK,ROOT/n/TASK,dirs_exist_ok=True)
    for n in ['r51.json','prepare_r51.py','pair_probe.py','env_pair.py','work.py','pair-check.mjs','metrics.py','compare.py','hashes.json','selection.json']:
        shutil.copyfile(OLD/n,ROOT/n)
    [j]=[j for j in p['jobs'] if j['task']==TASK]
    (ROOT/'environments.json').write_text(json.dumps([j]))
    s=(OLD/'run.py').read_text()
    s=sub(s,"len(rows)!=12 or len({r['task'] for r in rows})!=12","rows!="+repr([j]))
    s=sub(s,"files=['compare.py'", "files=['prepare_retry.py','pair-stream.mjs','compare.py'")
    s=sub(s,"generation='R5.1',","generation='R5.1',retry_of='"+EID+"',")
    (ROOT/'run.py').write_text(s)
    s=(OLD/'pair_solver.py').read_text()
    anchor="    (infra/'pair-responses.mjs').write_text(responses)"
    addition="""    from prepare_retry import adapt_guard
    (infra/'pair-stream.mjs').write_text(checked(ROOT/'pair-stream.mjs','"""+SHA+"""'))
    responses=adapt_guard(responses)
"""
    (ROOT/'pair_solver.py').write_text(sub(s,anchor,addition+anchor))
    s=(OLD/'pair-loader.mjs').read_text()
    (ROOT/'pair-loader.mjs').write_text(sub(s,'    guard:hash(', "    stream:hash(new URL('../infra/pair-stream.mjs',import.meta.url)),guard:hash("))
    print('PREPARED',TASK,EID,SHA)
if __name__=='__main__':
    os.umask(0o077)
    prepare()
