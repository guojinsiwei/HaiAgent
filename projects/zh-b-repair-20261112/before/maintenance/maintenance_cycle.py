"""One bounded server-wide maintenance cycle with ongoing discovery."""
from pathlib import Path
import fcntl
import hashlib
import json
import os
import runpy
import subprocess
import time
import uuid

W = Path(__file__).resolve().parent
PY = '/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
PINS = {'repair_asset_cache.py': '318dc84f1f167f3c6a143e84bde7da93e55cf364af94da0fc11eaaba417a3be2', 'server_patrol.py': '73f3e589073f488122c6927e040c5a1e438d950b2ab8f8ceda43cfc1b352c86d', 'zh50_case_recovery.py': '81ba48afbdf518088bbc78a12ee570caa53bc09244c345cbffecc29033b76418', 'zh50-case-recovery/authorization.json': 'e077585600e213a5d0f498e27a3ad72e1e210c308f4e57b7da02f244e9724786', 'zh_pair_maintenance.py': '32e16f88e695c4b4a485a77eff7455e8deadebd8d81c4c6f765ebfa30b5b9ff6', 'zh-pair-maintenance/authorization.json': '63e8e4ef2ae9c4de576193d29a9ebcd045b99c9ed662032d1a0c36a291bf1b72', 'zh_batch_maintenance.py': 'eaaf45652dd21b9cab1fc82ed4bef0b315decb6daa3ce99bea1187eb75b7e94e', 'zh-batch-maintenance/authorization.json': '922a184f3b8c66bf3b2eb514d2940ef87c7bc004ec6f3c94a5c90baa46743cf7', 'discovered_experiments.py': '06d821fc00d00a3b3498d8ff48194504e1dfc25b83127416001bb99758d195ac', 'resume_drained.py': '180d8b792d8d54bc3304e54117668164a8e5485e369743d611d2620c4fb1347c', 'reserved_quarantine.py': '4a1148f921fc6b560b89c4dcf3179d809095bca4ffa5bfdc0ad8ce86925e179c', 'baseline_resume.py': '57063918432d35e02aa5afe2c06839f543713d29a7ef39e99a594c0a86d3961e', 'shared_baseline.py': '50dc8e9f1c534346632a2e9d7324dca2ba7baa648c4ed2d9fbccd55097d0cb76', 'engineering-gap-audit-20261111/baseline_engineering.py': 'a438c09ab69d365e7d85267c296ab9941b3fdd7d446ddfc18685616dd55c08b1', 'project_recovery.py': 'f27946cb7bcca9df97ab63a17e68af872ff29a5ac9f394e0c2f6968678fafa94', 'shared_project.py': 'd1dc4c246fd91bcfe875dcbdce6d22682c0b0aab497a72cd5cd0c1b15ce9ee46', 'zh-a-frontier-gate-20261110/frontier_gate.py': 'ddd4d19db52725d411a5275f512fb69d1a5c969a34f4407d80a5784173cc6d10', 'shared_pool.py': '3336fd990f93ae6be41de33841d78a77d802ceb87cf3126453e5d3abf271e382', 'shared_adoption.py': '55ba558b85e6d8b009c0e113fc663095b25382d8df528e4f5add50b5fe31b27d', 'shared_worker.py': 'b8ce26fcbcd9ad6c104824ba72ec5897b185af52d7e4847a9d4c47a79af43269', 'continue_evaluation.py': 'fbdc4ca98e8069dabd5aa0d48ffccb0fb0fb16fb73b85559b5b9eaaad53db3c4', 'engineering-gap-audit-20261111/engineering_admission.py': 'f720cc9eb4af0ca13d9739c74fe671e85e30948e1b55eb6b67b34ea7e82eb3ad', 'engineering-gap-audit-20261111/adas_web_transport.py': '793e54d28d92f860ba4a0da0e9653bd66f9497c8b1ab5e0f041899b51081d5b4', 'launch_continuation.py': 'e7f3f285788a12c1ade16d6addb3b54176db4abdeca98a0e7f198c192adf523a', 'zh_dispatch_priority.py': 'b34d0f8a02d55b6bd673b93f3ca14caf8780dd8879a22dd2dd544de625e0a14c', 'adas_dispatch_priority.py': '7c9953555a2bfc43ba72984a53db2ed2e8c522780576f290d20547414341925b', 'rolling_baseline_support.py': '4f21583d8a1fbaf7084a125fae48e7faeb1f30b6f2476bc9572b4c94bd8d1aac', 'engineering-gap-audit-20261111/candidate_transport_v3.py': '7a5b9ca855f19b834ede9508cc5bf2c65555411a3fa539ca0c745b99a859e159', 'engineering-hotfix-20261111b/resilient_docker_read.py': '53fb436425d4bc880690112976b34d2608dc479f8d0cd0c9abd90651c4c3ac5a', 'engineering-hotfix-20261111b/lightweight_admission.py': 'cf94a54bc1e5028489567d3d38d35bbd6177095ed4c33ebd926d06dfb4a703c3', 'engineering-hotfix-20261111b/maintenance_binding.py': '17d01682b8799b37cb52f29cfc9947cce06825f98f18637ad592562830b8f6ea', 'engineering-web-audit-20261111c/zero_init_proof.py': 'ea3c84a15b1e9754409424426914213df0088d245b0baaca5843055fc6c4294a', 'engineering-web-audit-20261111c/candidate_contract_guard.py': 'c81035fea05ff6e6731c13f37b118e9fa2dcbcb6798ad4f6de26a2fca0ddd579', 'zh-created-guard-20261111/zh_created_guard.py': '157d933a90f80b24ce8138f239f06000b7fd8a3da8089558ab99613747578429', 'engineering-web-audit-20261111c/fixture_mount_guard.py': '5afd09303420feced2ac9cffafb38288299ee737eadf6c88131d357cb02b3d51', 'engineering-web-audit-20261111c/verified_browser.py': '6d202b66a603e4e32630dfe68eb1e5e7274c11c5a6f9cce78df664746b739c26', 'engineering-web-audit-20261111c/FIXTURE-OVERLAY.json': 'f2cc7de28ff00dc2e46ece15d5052f34f00e972892102154e1859a8b7df5a726', 'engineering-web-audit-20261111c/candidate_contract_guard_v2.py': '7f5d033c5f506cd243db04867e7730f07340ef48894cc0464d9ae8c5f3fa3441', 'engineering-web-audit-20261111c/baseline_contract_guard.py': '300351542fc17cd3c936323ecae2207da9afae51979bb8dbc6ce0d392cc11db4', 'aflow_browser_repair.py': 'ac3cfb35c21dfc7501cd0880d3fff4ddc11701f3b9a7d2dd5e8d4552a76f9361', 'zh_initial_frame.py': 'dfbbca4a31be28c94f15467fb6bca8c6ab4511ea89c2b7f05493b5e3b9dc93b9', 'zh-b-web-xvfb-20261112/zh_web_xvfb.py': '6080ef4bd76797ed355171a9d4810be106f1e89f6798fb9635a686f3a41d5c40', 'zh-b-web-xvfb-20261112/verified_browser.py': '936d08476106fcd0a70389dc1ef5aaea07be67fe625c32c0f7d93f9b66a14efd', 'zh-b-web-xvfb-20261112/FIXTURE-OVERLAY.json': 'd4706d89cbc77eb0c8b37d5289dac8aba17c7ac4c2b797c40ba22131bb85a1b8'}


AFLOW_OS_SUPPLEMENT = 'aflow-os-supplement-20261112'
PINS.update({
    'aflow-os-supplement-20261112/aflow_os_supplement.py': 'b12172f4c062cccfaff5717b2c662668be7447986fe1cacfbc52ba6f8f05996b',
    'aflow-os-supplement-20261112/authorization.json': '5348893382beb2844775c013d4482a37f292a4996f3c3fb1ee578c9ee9c8ca39',
    'aflow-os-supplement-20261112/fixture.json': '3300289162489c57af75117f3582603ead08ccb630bfd2002ecc7cdc8ec6574b',
})

def pinned(*names):
    names = tuple(dict.fromkeys((*names, *('engineering-gap-audit-20261111/engineering_admission.py', 'engineering-gap-audit-20261111/baseline_engineering.py', 'engineering-gap-audit-20261111/adas_web_transport.py', 'engineering-gap-audit-20261111/candidate_transport_v3.py'))))
    try:
        return all(not (W / name).is_symlink()
                   and hashlib.sha256((W / name).read_bytes()).hexdigest() == PINS[name]
                   for name in names)
    except (OSError, KeyError):
        return False


def execute(argv, timeout, log):
    # Cache maintenance is offline. Any recovery dispatch uses its own verified credential loader.
    env = os.environ.copy()
    env.update(CUDA_VISIBLE_DEVICES='', NVIDIA_VISIBLE_DEVICES='void')
    with (W / log).open('ab') as out:
        try:
            result = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, timeout=timeout, env=env)
            return {'exit_code': result.returncode}
        except subprocess.TimeoutExpired:
            return {'status': 'maintenance_helper_timeout'}
        except OSError as error:
            return {'status': 'maintenance_helper_error', 'error_type': type(error).__name__}



def check_aflow_os_supplement():
    directory = AFLOW_OS_SUPPLEMENT
    script = f'{directory}/aflow_os_supplement.py'
    if not pinned(script, f'{directory}/authorization.json', f'{directory}/fixture.json',
                  'project_recovery.py', 'shared_project.py', 'shared_pool.py', 'shared_worker.py',
                  'engineering-web-audit-20261111c/fixture_mount_guard.py'):
        return {'status': 'hash_mismatch_no_execution'}
    if any((W / name).exists() for name in ('USER-STOP.json', 'MAINTENANCE-HOLD.json', 'ENGINEERING-HOLD.json')):
        return {'status': 'hold_preserved'}
    env = dict(os.environ, CUDA_VISIBLE_DEVICES='', NVIDIA_VISIBLE_DEVICES='void')
    try:
        with (W / directory / 'patrol.log').open('ab') as out:
            out.write(f'\n[{time.time():.3f}] AFlow OSWorld supplement check\n'.encode())
            out.flush()
            process = subprocess.Popen(['/usr/bin/python3', '-B', '-u', str(W / script), '--run'],
                                       cwd=W, env=env, stdin=subprocess.DEVNULL,
                                       stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as error:
        return {'status': 'maintenance_helper_error', 'error_type': type(error).__name__}
    return {'status': 'check_started', 'pid': process.pid}


def main():
    with (W / 'cycle.lock').open('a') as lease:
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if not pinned('discovered_experiments.py'):
            raise RuntimeError('experiment discovery source hash mismatch')
        receipt = {'at': time.time(), 'scope': 'all_visible_experiments_with_dynamic_registration',
                   'model_replay': False, 'training_restart': False}
        # A repair failure never prevents the other pipelines from being inspected.
        try:
            if pinned('zh-a-frontier-gate-20261110/frontier_gate.py', 'shared_pool.py',
                      'zh-batch-maintenance/authorization.json'):
                receipt['dispatch_frontier'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'zh-a-frontier-gate-20261110/frontier_gate.py'), '--kick'],
                    15, 'dispatch-frontier-check.log')
                try:
                    frontier = runpy.run_path(str(W / 'zh-a-frontier-gate-20261110/frontier_gate.py'))
                    receipt['execution_capacity'] = frontier['lease_snapshot']()
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            else:
                receipt['dispatch_frontier'] = {'status': 'hash_mismatch_no_execution'}
            if pinned('repair_asset_cache.py'):
                receipt['asset_repair'] = execute(
                    [PY, '-B', str(W / 'repair_asset_cache.py'), '--manifest',
                     str(W / 'continuation-authorization.json'), '--all-evolution'],
                    130, 'asset-repair.log')
            else:
                receipt['asset_repair'] = {'status': 'hash_mismatch_no_execution'}
            if pinned('resume_drained.py', 'reserved_quarantine.py', 'continue_evaluation.py',
                      'engineering-gap-audit-20261111/engineering_admission.py',
                      'engineering-gap-audit-20261111/adas_web_transport.py', 'zh_dispatch_priority.py', 'adas_dispatch_priority.py', 'launch_continuation.py',
                      'shared_pool.py', 'shared_adoption.py', 'shared_worker.py'):
                receipt['drained_resume'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'resume_drained.py')],
                    150, 'resume-check.log')
            else:
                receipt['drained_resume'] = {'status': 'hash_mismatch_no_execution'}
            if pinned('baseline_resume.py', 'shared_baseline.py', 'engineering-gap-audit-20261111/baseline_engineering.py', 'zh_dispatch_priority.py', 'rolling_baseline_support.py',
                      'shared_pool.py', 'shared_adoption.py', 'shared_worker.py'):
                receipt['baseline_resume'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'baseline_resume.py'), '--kick'],
                    30, 'baseline-resume-check.log')
            else:
                receipt['baseline_resume'] = {'status': 'hash_mismatch_no_execution'}
            if pinned('project_recovery.py', 'shared_project.py', 'shared_pool.py', 'aflow_browser_repair.py', 'engineering-gap-audit-20261111/engineering_admission.py',
                      'shared_adoption.py', 'shared_worker.py', 'zh_dispatch_priority.py'):
                receipt['project_recovery'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'project_recovery.py'), '--kick'],
                    30, 'project-recovery-check.log')
            else:
                receipt['project_recovery'] = {'status': 'hash_mismatch_no_execution'}
            receipt['aflow_os_supplement'] = check_aflow_os_supplement()
            if pinned('zh_batch_maintenance.py', 'zh-batch-maintenance/authorization.json'):
                receipt['zh_a_recovery'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'zh_batch_maintenance.py'), '--kick'],
                    60, 'zh-a-maintenance.log')
            else:
                receipt['zh_a_recovery'] = {'status': 'hash_mismatch_no_execution'}
            if pinned('zh_pair_maintenance.py', 'zh-pair-maintenance/authorization.json', 'shared_pool.py', 'zh-created-guard-20261111/zh_created_guard.py', 'zh_initial_frame.py', 'zh-b-web-xvfb-20261112/zh_web_xvfb.py', 'zh-b-web-xvfb-20261112/verified_browser.py', 'zh-b-web-xvfb-20261112/FIXTURE-OVERLAY.json', 'engineering-web-audit-20261111c/fixture_mount_guard.py'):
                receipt['zh_fullgraph_pair'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'zh_pair_maintenance.py'), '--kick'],
                    45, 'zh-pair-maintenance.log')
            else:
                receipt['zh_fullgraph_pair'] = {'status': 'hash_mismatch_no_execution'}
            if pinned('zh50_case_recovery.py', 'zh50-case-recovery/authorization.json', 'shared_pool.py'):
                receipt['zh50_case_recovery'] = execute(
                    ['/usr/bin/python3', '-B', str(W / 'zh50_case_recovery.py'), '--kick'],
                    45, 'zh50-case-recovery.log')
            else:
                receipt['zh50_case_recovery'] = {'status': 'hash_mismatch_no_execution'}
        finally:
            if pinned('server_patrol.py'):
                receipt['inspection'] = execute(
                    ['/usr/bin/python3', '-B', '-u', str(W / 'server_patrol.py')],
                    165, 'inspection.log')
            else:
                receipt['inspection'] = {'status': 'hash_mismatch_no_execution'}
            if (receipt['inspection'].get('exit_code') == 0 and pinned('repair_asset_cache.py')
                    and not any((W / name).exists() for name in ('USER-STOP.json', 'MAINTENANCE-HOLD.json'))):
                receipt['registered_project_repairs'] = execute(
                    [PY, '-B', str(W / 'repair_asset_cache.py'), '--registered-projects'],
                    100, 'registered-project-repair.log')
            receipt['finished_at'] = time.time()
            p = W / ('cycle-latest.' + uuid.uuid4().hex + '.tmp')
            p.write_text(json.dumps(receipt, indent=2) + '\n')
            p.replace(W / 'cycle-latest.json')


if __name__ == '__main__':
    main()
