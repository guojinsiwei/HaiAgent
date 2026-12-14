"""Prepare an offline v8 paired campaign. This entry point never dispatches it.

--plan-only uses local Node and source files. Staging additionally requires
Linux, the adjacent delta2_adaptive scripts, frozen GPT template and local
Docker images. The inherited live ingress check remains in the campaign.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT.parent/'delta2_adaptive/scripts'
MODE = 'develop-no-monitor'
PEER = '86.53.207.207'


def host_module():
    # Private instance. Neither the original plan function nor the v5 files
    # used by other processes are changed.
    spec = importlib.util.spec_from_file_location('v8_host', COMMON/'stage-tb2.py')
    host = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(host)
    return host


def plan(study, mode, source_hash, *, node='node'):
    if mode != MODE:
        raise ValueError('Expected develop-no-monitor')
    checked = subprocess.check_output([node, ROOT/'scripts/validate-study.mjs', study])
    result = json.loads(checked)
    if result['sourceHash'] != source_hash or result['mode'] != mode:
        raise ValueError('The staged solver differs from the registered v8 source')
    return result


def check_template(protocol):
    ingress = protocol['approved_ingress']
    if (ingress['hostname'] != 'api-cn.relaycore.cn' or ingress['pinned_ipv4'] != PEER or
            protocol['cross_task_memory'] is not False or protocol['experiment']['concurrency'] != 8 or
            not re.fullmatch('[0-9a-f]{64}', protocol['shared_provider_guard_sha256'])):
        raise ValueError('Changed GPT ingress, memory, concurrency or shared provider guard')


def bind_host(host, root, registration):
    # Same numeric-only peer binding as the previous pin.py, installed before
    # the host hashes its files. TLS still uses the original endpoint name.
    host.replace(root/'model_proxy.py', 'try:addresses=socket.getaddrinfo(host,port,family,socket.SOCK_STREAM)',
                 f"""try:
            if host!='api-cn.relaycore.cn' or port!=443 or REGIONAL_INGRESS!=frozenset(('{PEER}',)):
                raise OSError('unapproved_model_peer')
            addresses=(socket.getaddrinfo('{PEER}',443,socket.AF_INET,socket.SOCK_STREAM,0,socket.AI_NUMERICHOST)
                       if family==socket.AF_INET else [])""")
    ids = {'incumbent': registration['parentId'], 'challenger': registration['candidateId']}
    runner = root/'budget-overlay/hld-new/container-run.mjs'
    host.replace(runner, 'delete env.DELTA_REVIEW_POLICY;', f"""delete env.DELTA_REVIEW_POLICY;
if (bundle.workflowPin?.validation!=={json.dumps(registration['studyId'])} ||
    bundle.workflowPin?.sourceHash!=={json.dumps(registration['sourceHash'])})
  throw Error('Unexpected v8 study or solver');
env.HLD_PLANNER_PROTOCOL ??= '3';
env.DELTA_V8_POLICY_ID=({json.dumps(ids)})[bundle.workflowPin.trialArm];""")


def stage(study, destination, *, node='node', template=None, task_cache=None, check_only=False):
    host = host_module()
    template = template or host.TEMPLATE
    check_template(host.read(template/'protocol.json'))
    original_patch = host.patch_host
    with tempfile.TemporaryDirectory(prefix='harness-v8-') as scratch:
        local = Path(scratch)
        # Stage from a private snapshot, including both policy files. The
        # common builder uses one project root for solver and host helpers.
        inputs, project = local/'study', local/'project'
        inputs.mkdir()
        for name in ('paired-study.json', 'incumbent.json', 'challenger.json'):
            shutil.copyfile(study/name, inputs/name)
        shutil.copytree(ROOT/'src', project/'src')
        shutil.copyfile(ROOT/'package.json', project/'package.json')
        (project/'scripts').mkdir()
        for script in ('monitor-ablation.mjs', 'restore-checkpoint.mjs'):
            shutil.copyfile(ROOT/'scripts'/script, project/'scripts'/script)
        for script in ('overlap_capacity.py', 'timing_ingress.py'):
            shutil.copyfile(COMMON/script, project/'scripts'/script)
        registration = host.read(inputs/'paired-study.json')

        def patch(root, arms):
            original_patch(root, arms)
            bind_host(host, root, registration)

        host.patch_host = patch
        host.plan = lambda folder, mode, source: plan(folder, mode, source, node=node)
        sys.path.insert(0, str(COMMON))  # monitor_ablation.install from the frozen builder
        try:
            return host.stage(template, project, inputs, MODE, destination,
                              check_only=check_only, task_cache=task_cache)
        finally:
            sys.path.pop(0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    parser.add_argument('destination', type=Path, nargs='?')
    parser.add_argument('--node', default='node')
    parser.add_argument('--template', type=Path)
    parser.add_argument('--task-cache', type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--plan-only', action='store_true')
    action.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    if args.plan_only:
        host = host_module()
        result = plan(args.study, MODE, host.source_hashes(host.source_modules(ROOT))[1], node=args.node)
    elif not args.destination:
        parser.error('destination required for staging')
    else:
        result = stage(args.study.resolve(), args.destination.resolve(), node=args.node,
                       template=args.template and args.template.resolve(), check_only=args.check_only,
                       task_cache=args.task_cache and args.task_cache.resolve())
    print(json.dumps(result))
