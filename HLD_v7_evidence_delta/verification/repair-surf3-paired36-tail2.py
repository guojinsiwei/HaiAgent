"""Retry the two remaining surf3 faults with conservative provider reservations."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE = Path('/mnt/data3/surf3/tb2-delta-recuris-paired36-relaycore-20261206-surf3')
RECOVERY = BASE.with_name(BASE.name+'-tail-repair1')
DEST = BASE.with_name(BASE.name+'-tail-fix2')
SURCHARGE_CEILING = 65536


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, indent=2)+'\n')


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def replace(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new, 1)


def failed_row(root, task):
    row, = [r for r in read(root/'health.json')['rows'] if r['task']==task and r['arm']=='hld-new']
    assert row['state']=='engineering_failure'
    trial=Path(row['result']['trial'])
    assert trial.is_relative_to(root)
    lifecycle=read(trial/'lifecycle.json')
    assert lifecycle['stage']=='cleanup_succeeded' and not lifecycle.get('failures')
    return row,trial


def stage_ledger(root):
    path=root/'spending.py'
    code=replace(path.read_text(), "        reserve = p['input_ceiling_tokens'] * 2 + maximum * 8",
        """        # Billing can report more output than the provider request envelope.
        # Hold the configured accounting headroom before dispatch; send the
        # original maximum unchanged and settle every reported charge in full.
        billing_output = max(maximum, p.get('provider_billed_output_reservation_tokens', maximum))
        reserve = p['input_ceiling_tokens'] * 2 + billing_output * 8""")
    code=replace(code,"            if state != 'reserved':",
        """            reason='usage_unavailable' if actual is None else 'usage_exceeds_model_ceiling' if actual > reserve else None
            if state != 'reserved':""")
    code=replace(code,"task_halt_reason='usage_unavailable' if actual is None else None",
                 "task_halt_reason=reason")
    code=replace(code,"            # Keep the entire uncertain charge, but stop only this solver.\n"
        "            reason='usage_unavailable' if actual is None else 'usage_exceeds_model_ceiling' if actual > reserve else None\n",
        "            # Keep the entire uncertain charge, but stop only this solver.\n")
    path.write_text(code)


def test_ledger(root):
    script=r"""
from pathlib import Path
import json, tempfile
from spending import Ledger, BudgetError
profile=json.loads(Path('budget-profile.json').read_text())
job=profile['jobs'][0]
def request(id, maximum):
    return dict(id=id,job=job,arm='kz',endpoint=profile['endpoint'],model=profile['model'],max_tokens=maximum)
def denied(ledger, payload, reason):
    try: ledger.reserve(payload)
    except BudgetError as e: assert e.reason==reason,(e.reason,reason)
    else: raise AssertionError('request should have been denied')
with tempfile.TemporaryDirectory() as tmp:
    ledger=Ledger(Path(tmp)/'observed.sqlite',profile)
    reserve=ledger.reserve(request('overage-observed',4096))['reserved_microcny']
    assert reserve==780288
    actual=439022
    observed=ledger.settle(dict(id='overage-observed',tokens=actual))
    assert observed['task_halt_reason'] is None and observed['settled_microcny']==actual
    denied(ledger,request('larger-model-request',16385),'invalid_output_reservation')
    assert ledger.reserve(request('another-request',16384))['reserved_microcny']==reserve
    too_much=dict(id='another-request',tokens=reserve+1)
    for _ in range(2):
        halted=ledger.settle(too_much)
        assert halted['task_halt_reason']=='usage_exceeds_model_ceiling'
        assert halted['settled_microcny']==actual+reserve+1
    unknown=Ledger(Path(tmp)/'unknown.sqlite',profile)
    unknown.reserve(request('unknown',4096))
    result=unknown.settle(dict(id='unknown',tokens=None))
    assert result['uncertain_microcny']==reserve and result['task_halt_reason']=='usage_unavailable'
    for i in range(24):
        unknown.reserve(request(str(i),4096))
        unknown.settle(dict(id=str(i),tokens=reserve))
    denied(unknown,request('past-budget',4096),'per_task_budget_exhausted')
print('PASS observed overage charged in full; model limit, excessive usage, unknown usage and CNY cap enforced')
"""
    proc=subprocess.run([root/'venv/bin/python','-B','-c',script],cwd=root,
                        capture_output=True,text=True,timeout=40)
    (root/'ledger-offline.log').write_text(proc.stdout+proc.stderr)
    print(proc.stdout+proc.stderr,flush=True)
    proc.check_returncode()


def stage():
    assert not DEST.exists()
    mteb,mt=failed_row(BASE,'mteb-retrieve')
    chess,ct=failed_row(RECOVERY,'regex-chess')
    live=ct/'agent/live'
    assert read(live/'budget-stop.json')['reason']=='usage_exceeds_model_ceiling'
    log=[json.loads(line) for line in (mt/'agent/live/dsh.jsonl').read_text().splitlines()[-20:]]
    assert any((e.get('reason') or {}).get('kind')=='max-tokens' for e in log if isinstance(e.get('reason'),dict))
    pins=read(RECOVERY/'ready.json')['files']
    assert all(digest(RECOVERY/name)==value for name,value in pins.items())
    root=Path(tempfile.mkdtemp(prefix='.tb2-tail-fix2-',dir=BASE.parent))
    for name in pins:
        if name.endswith('.tar.gz') or name.endswith('-debs.tar'):
            os.link(RECOVERY/name,root/name)
        else:
            shutil.copy2(RECOVERY/name,root/name)
    for name in ('venv','dependencies','dependency-cache','environment-locks','image-cache','image-admissions','smoke'):
        (root/name).symlink_to((BASE/name).resolve(),target_is_directory=True)
    rows=[mteb,chess]
    tasks=[r['task'] for r in rows]
    cfg=read(BASE/'tasks.json')
    cfg['tasks']=[r for r in cfg['tasks'] if r['name'] in tasks]
    assert [r['name'] for r in cfg['tasks']]==tasks
    queue=[dict(task=r['task'],arm=r['arm'],stage='first',job=r['job']+'-tailfix2',state='pending') for r in rows]
    budget=read(RECOVERY/'budget-profile.json')
    budget.update(jobs=[r['job'] for r in queue],campaign_limit_microcny=40_000_000,
                  provider_billed_output_reservation_tokens=SURCHARGE_CEILING)
    experiment=read(RECOVERY/'experiment.json')
    experiment.update(task_count=2,trial_count=2,campaign_cny=40)
    protocol=read(RECOVERY/'protocol.json')
    protocol['budget']['campaign_cny']=40
    protocol.update(experiment=experiment,selection=tasks,total_trials=2,max_trials_with_retry=2,
                    provider_billed_output_reservation_tokens=SURCHARGE_CEILING)
    failures={mteb['job']:dict(trial=str(mt),fault='max-tokens',resolution='reuse validated tail guard'),
              chess['job']:dict(trial=str(ct),fault='usage_exceeds_model_ceiling',resolution='charge observed usage with larger up-front reserve')}
    for name,payload in [('claimed-pending.json',dict(rows=queue)),('tasks.json',cfg),('budget-profile.json',budget),
                         ('experiment.json',experiment),('protocol.json',protocol),('original-failures.json',failures)]:
        write(root/name,payload)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={tasks!r}
    assert read('claimed-pending.json')['rows']=={queue!r}
""")
    stage_ledger(root)
    campaign=root/'campaign.py'
    campaign.write_text(replace(replace(campaign.read_text(),'port=55921','port=55922'),
                                'total_trials=8,retry_batches=0','total_trials=2,retry_batches=0'))
    write(root/'ready.json',dict(passed=True,files={name:digest(root/name) for name in pins}))
    test_ledger(root)
    subprocess.run([root/'venv/bin/python','-B',root/'campaign.py'],cwd=root,check=True,timeout=90)
    write(root/'validation.json',dict(passed=True,offline_model_calls=0,prior=failures))
    root.rename(DEST)
    subprocess.run([DEST/'venv/bin/python','-B',DEST/'dispatch.py','launch'],cwd=DEST,check=True,timeout=100)


if __name__=='__main__':
    with (BASE/'.surf3-tail-fix2.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage()
