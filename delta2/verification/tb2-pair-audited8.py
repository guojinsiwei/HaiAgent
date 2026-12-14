"""Start a fresh 8+8 trial from verified sealed inputs and record RelayCore billing."""
import collections
import argparse
import datetime
import http.client
import json
import runpy
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from pathlib import Path

BASE = Path.cwd()
FIX = BASE.with_name(BASE.name+'-no-wall')
DEST = BASE.with_name('tb2-delta-paired8-audited-20261210-capfix1')
HERE = Path(__file__).resolve().parent


def usage():
    key_file=Path.home()/'.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'
    assert key_file.stat().st_mode & 0o777 == 0o600
    key=key_file.read_text().strip()
    assert key.endswith('0c38')
    conn=http.client.HTTPSConnection('api.relaycore.cn',timeout=20)
    try:
        conn.request('GET','/v1/usage',headers={'Authorization':'Bearer '+key,'Accept':'application/json'})
        response=conn.getresponse()
        assert response.status==200
        data=json.load(response)
    finally:
        conn.close()
    assert data['isValid'] and data['unit']=='USD'
    return dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),key_suffix=key[-4:],
                unit=data['unit'],quota=data['quota'],today=data['usage']['today'],model_stats=data['model_stats'])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage-only',action='store_true')
    options=parser.parse_args()
    assert not DEST.exists()
    helpers=runpy.run_path(str(BASE/'tb2-pair-expand.py'))
    read,write,sha,patch=(helpers[k] for k in ('read','write','sha','patch'))
    old=read(BASE/'ready.json')['files']
    fixed=read(FIX/'ready.json')['files']
    selected=read(BASE/'claimed-pending.json')['rows']
    pairs=collections.Counter(row['task'] for row in selected)
    assert len(pairs)==8 and all(n==2 for n in pairs.values())
    assert all({row['arm'] for row in selected if row['task']==task}=={'hld-new','delta2'} for task in pairs)
    stage=Path(tempfile.mkdtemp(prefix='.delta2-audited-',dir=BASE.parent))
    helpers['prepare'](stage,selected)
    helpers['seal_shard'](stage,selected)
    for p in (FIX/'budget-overlay').rglob('*'):
        if p.is_file():
            rel=p.relative_to(FIX).as_posix()
            assert sha(p)==fixed[rel]
            shutil.copy2(p,stage/rel)
    # Record public response metadata only, preserving the original response bytes.
    repair=runpy.run_path(str(HERE/'tb2-pair-transport-repair.py'))['repair_output_cap']
    for arm in ('hld-new','delta2'):
        guard=stage/'budget-overlay'/arm/'provider-guard.mjs'
        guard.write_text(repair(guard.read_text()))
        anchor="      const streamError=events.find(e=>e?.type==='error');"
        patch(guard,anchor,"""      const startMessage=events.find(e=>e?.type==='message_start')?.message;
      const returnedModel=startMessage?.model??value?.model;
      record({event:'relay_response_metadata',lease,
        model:typeof returnedModel==='string'?returnedModel.slice(0,120):null,
        block_types:events.filter(e=>e?.type==='content_block_start')
          .map(e=>e.content_block?.type).filter(t=>['text','thinking','redacted_thinking','tool_use'].includes(t)),
        stop_reason:events.find(e=>e?.type==='message_delta')?.delta?.stop_reason??null});
"""+anchor)
    left=stage/'budget-overlay/hld-new'
    right=stage/'budget-overlay/delta2'
    for file in left.rglob('*'):
        if not file.is_file():continue
        other=right/file.relative_to(left)
        if file.name=='hld-old.patch.yml':
            assert other.read_text().replace('        delta2Workflow: "/opt/kz/delta2-program.json"\n','')==file.read_text()
        else:assert sha(other)==sha(file),file
    with tempfile.TemporaryDirectory(dir=stage) as scratch:
        tmp=Path(scratch)
        with tarfile.open(BASE/'hld-new.tar.gz') as tar:
            for name in ('relay-recovery.mjs','spending-client.mjs','messages-protocol.mjs'):
                (tmp/name).write_bytes(tar.extractfile('kz/'+name).read())
            node=tmp/'node'
            node.write_bytes(tar.extractfile('node/bin/node').read())
            node.chmod(0o700)
        for n in ('provider-guard.mjs','deadline.mjs'):
            shutil.copy2(left/n,tmp/n)
        shutil.copy2(BASE/'tb2-pair-retry-smoke.mjs',tmp/'smoke.mjs')
        subprocess.run([node,tmp/'smoke.mjs'],cwd=tmp,check=True,timeout=45)
        cap_test=tmp/'tb2-pair-capped-tool-smoke.mjs'
        shutil.copy2(HERE/cap_test.name,cap_test)
        checks=subprocess.run([node,cap_test],cwd=tmp,check=True,timeout=45,text=True,capture_output=True)
        (stage/'output-cap-checks.log').write_text(checks.stdout)
        print(checks.stdout,flush=True)
    patch(stage/'campaign.py','PORT=33958','PORT=33963')
    patch(stage/'campaign.py','port=56460','port=56467')
    patch(stage/'campaign.py','if len(active)>=8:break','if len(active)>=12:break')
    patch(stage/'campaign.py','total_concurrency=8','total_concurrency=12')
    (stage/'supplement_capacity.py').write_text('def supplement_request_cap():\n    return 6\n')
    profile=read(stage/'budget-profile.json')
    profile['solver_seconds']=None
    experiment=read(stage/'experiment.json')
    experiment.update(solver_seconds=None,concurrency=12)
    protocol=read(stage/'protocol.json')
    protocol.update(experiment=experiment,concurrency=dict(total=12,model_requests=6),
                    shared_provider_guard_sha256=sha(left/'provider-guard.mjs'),
                    comparison='Fresh paired benchmark on the prespecified eight tasks.')
    protocol['budget']['server_solver_seconds']=None
    assert not protocol['thinking'] and protocol['temperature']==0 and not protocol['cross_task_memory']
    assert profile['model']=='deepseek-flash' and profile['endpoint']=='https://api.relaycore.cn/v1/messages'
    assert (profile['requests_per_task'],profile['tools_per_task'],profile['task_limit_microcny'])==(400,600,50000000)
    assert profile['max_output_tokens']==16384 and len(profile['jobs'])==16
    write(stage/'protocol.json',protocol)
    write(stage/'budget-profile.json',profile)
    write(stage/'experiment.json',experiment)
    patch(stage/'experiment.py',str(dict(experiment,solver_seconds=7200,concurrency=4)),str(experiment))
    patch(stage/'budget-overlay/hld-new/shared-budget.mjs','seconds:7200','seconds:null')
    patch(stage/'budget-overlay/delta2/shared-budget.mjs','seconds:7200','seconds:null')
    ledger={}
    for p in (BASE,BASE.with_name(BASE.name+'-expand'),FIX):
        con=sqlite3.connect('file:'+str(p/'spending.sqlite')+'?mode=ro',uri=True)
        try:ledger[p.name]=con.execute('select state,count(*),sum(actual),sum(reserved) from calls group by state').fetchall()
        finally:con.close()
    from relay_region import install
    install(stage)
    import llm_identity
    llm_identity.install(stage)
    shutil.copy2(HERE/'tb2-pair-summary.py',stage/'pair-summary.py')
    if not options.stage_only:
        runpy.run_path(str(stage/'model_proxy.py'))['require_regional_ingress']()
        write(stage/'billing-before.json',usage())
    write(stage/'audit.json',dict(pair_tasks=list(pairs),previous_ledger_microcny=ledger,
         source_archives={n:sha(stage/n) for n in ('hld-new.tar.gz','delta2.tar.gz')},
         model_request_cap=6,server_solver_seconds=None,provider_unit='USD',local_ledger_unit='microCNY'))
    names=set(old)|{'output-cap-checks.log'}|{p.relative_to(stage).as_posix() for p in (stage/'budget-overlay').rglob('*') if p.is_file()}
    write(stage/'ready.json',dict(passed=True,files={n:sha(stage/n) for n in sorted(names)}))
    subprocess.run([BASE/'venv/bin/python','-B',stage/'campaign.py'],cwd=stage,check=True,timeout=120)
    shutil.copy2(__file__,stage/'audited-deploy.py')
    stage.rename(DEST)
    if options.stage_only:
        print('Verified, staged without launch:',DEST)
        return
    subprocess.run([DEST/'venv/bin/python','-B',DEST/'dispatch.py','launch'],cwd=DEST,check=True,timeout=100)
    print(DEST)


if __name__=='__main__':
    main()
