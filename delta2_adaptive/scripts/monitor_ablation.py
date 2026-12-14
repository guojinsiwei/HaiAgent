"""Install the two fixed-policy Monitor treatments in a fresh campaign."""
import shutil


def install(root, project, *, fixed_monitor_off=False):
    overlay = root / 'budget-overlay/hld-new'

    def replace(path, old, new):
        data = path.read_text()
        if data.count(old) != 1:
            raise ValueError(f'Unexpected host template in {path.name}')
        path.write_text(data.replace(old, new))

    patch = overlay / 'gpt-delta.patch.yml'
    replace(patch, '/opt/hld-old/src/plugin.mjs', '/opt/kz/monitor-ablation.mjs')
    off = overlay / 'gpt-delta-monitor-off.patch.yml'
    shutil.copy2(patch, off)
    replace(off, 'monitorEnabled: true', 'monitorEnabled: false')
    shutil.copy2(project / 'scripts/monitor-ablation.mjs', overlay / 'monitor-ablation.mjs')
    pin = root / 'timing_binding.py'
    monitor_arm = "'monitor-off'" if fixed_monitor_off else "job['arm']"
    replace(pin, 'policy=policy,file=', f"monitorArm={monitor_arm},trialArm=job['arm'],policy=policy,file=")
    runner = overlay / 'container-run.mjs'
    replace(runner, 'delete env.DELTA_REVIEW_POLICY;', """delete env.DELTA_REVIEW_POLICY;
if (!['monitor-on','monitor-off'].includes(bundle.workflowPin?.monitorArm)) throw Error('Missing registered Monitor arm');
env.DELTA_MONITOR_ARM=bundle.workflowPin.monitorArm;
env.DELTA_TRIAL_ARM=bundle.workflowPin.trialArm;""")
    replace(runner, "['gpt-delta.patch.yml']", "[env.DELTA_MONITOR_ARM==='monitor-off'?'gpt-delta-monitor-off.patch.yml':'gpt-delta.patch.yml']")
    transport = overlay / 'relay-gpt-responses.mjs'
    replace(transport, 'const context=gptRequestScope.getStore()??{};', """const context=gptRequestScope.getStore()??{};
    if (process.env.DELTA_MONITOR_ARM==='monitor-off' && context.role==='monitor') {
      stop('provider-stop','monitor_ablation_contract_violation');
      throw Error('Disabled Monitor attempted a model request');
    }""")
    probe = root / 'entry_probe.py'
    replace(probe, "    pin=payload['workflowPin']", """    pin=payload['workflowPin']
    actual=await agent.exec_as_root(environment,'cat /logs/agent/live/monitor-ablation.json',timeout_sec=15)
    receipt=json.loads(actual.stdout)
    assert actual.return_code==0 and receipt['arm']==pin['monitorArm'] and receipt['monitorEnabled']==(pin['monitorArm']=='monitor-on')
    assert receipt['plannerEnabled'] and receipt['criticEnabled'] and receipt['policy']==pin['policy'] and receipt['trialArm']==pin['trialArm']
    assert receipt['task']==pin['task'] and receipt['validation']==pin['validation']""")
