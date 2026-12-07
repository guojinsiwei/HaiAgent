"""Independent v6 episode adapter; shared native environment and canonical billing only."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT/'deployment.json').read_text())
BASE = Path(CONFIG['base'])
sys.path[:0] = [str(ROOT/'src'), str(BASE), str(BASE/'SAGE/src')]
import parallel_test_queue as parallel
import wz7_env
c = parallel.c
BASE_STOP, BASE_WRITE, BASE_READ = c.check_stop, c.write, c.read
FAILED_REQUEST = False


def write(path, value):
    path = Path(path)
    temp = path.with_name(path.name + '.' + str(os.getpid()) + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def stopped():
    return (ROOT/'USER-STOP').exists() or (BASE/'USER-STOP').exists()


def check_stop():
    if budget_limits_disabled():
        for name in ('USER-STOP', 'API-BLOCKED.json', 'HOLD.json'):
            path = BASE/name
            if path.exists():
                if name == 'HOLD.json' and BASE_READ(path).get('reason') == 'campaign_budget':
                    continue
                raise RuntimeError('Shared stop or unresolved request hold: '+name)
    else:
        BASE_STOP()
    if stopped() or FAILED_REQUEST:
        raise RuntimeError('Stopped or uncertain request; no automatic replay')


def budget_limits_disabled():
    return CONFIG.get('cumulative_budget_limits', 'original') is None


def effective_read(path):
    value = BASE_READ(path)
    if Path(path) == BASE/'plan.json' and budget_limits_disabled():
        # An explicit per-deployment override; the canonical ledger and its
        # historical plan remain unchanged. Infinity exists only in memory.
        value = dict(value, max_total_tokens=float('inf'), max_total_calls=float('inf'))
    return value


def scoped_write(path, value):
    global FAILED_REQUEST
    if Path(path) == BASE/'HOLD.json' and value.get('status') == 'unknown':
        FAILED_REQUEST = True
        path = ROOT/'request-holds'/(value['id']+'.json')
    BASE_WRITE(path,value)


def configure():
    # Keep the original meter on its canonical shared ledger and 15 API locks.
    c.write = scoped_write
    c.check_stop = check_stop
    c.read = effective_read
    wz7_env.ROOT = ROOT
    wz7_env.stopped = stopped
    wz7_env.verify_pins()


def client(module, arm):
    from openai import OpenAI
    from types import SimpleNamespace
    cfg = c.read(BASE/'runtime.json')
    sdk = OpenAI(base_url=cfg['base_url'], api_key=Path(cfg['api_key_file']).read_text().strip(),
                 max_retries=0, timeout=CONFIG['settings']['request_timeout'])
    class Actor(module.OpenCUAClient):
        def complete(self, role, state, images):
            self.role = role
            return super().complete(role,state,images)
    actor = Actor(base_url=cfg['base_url'],api_key='',client=sdk,settings=module.Settings(**CONFIG['settings']))
    def create(**kwargs):
        kwargs['max_tokens'] = CONFIG['role_output_caps'].get(actor.role,8192)
        category = ROOT.name+'.'+arm+('.assistance' if actor.role=='repair' else '.project')
        return parallel.metered(sdk,actor.role,category,**kwargs)
    actor.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)),close=sdk.close)
    return actor


def one(index):
    return one_job(CONFIG['jobs'][index])


def one_job(job):
    configure()
    check_stop()
    if job['arm'] != 'v6': raise ValueError('This deployment only owns SAGE_v6')
    module = importlib.import_module('sage6')
    experiment = importlib.import_module(module.__name__+'.experiment')
    maintenance = importlib.import_module(module.__name__+'.maintenance')
    from shared_gui import install_action_validation, protect_gui_commands
    from native_environment import prepare
    install_action_validation(package=module.__name__)
    policy = module.Workflow.from_dict(job['workflow'])
    out = (ROOT/job['out']).resolve()
    if not out.is_relative_to(ROOT) or out == ROOT:
        raise ValueError('Attempt must belong to deployment')
    trace = module.Trace(out)
    def expired(*args):
        raise TimeoutError('SAGE_v6 episode deadline')
    signal.signal(signal.SIGALRM,expired)
    signal.signal(signal.SIGTERM,expired)
    signal.alarm(CONFIG['settings']['seconds']+2100)
    try:
        grade = experiment.run_case(job['task'],
            lambda task:protect_gui_commands(prepare(wz7_env.create_desktop,task,trace.directory)),
            lambda task:client(module,job.get('category',job['arm'])),trace=trace,settings=module.Settings(**CONFIG['settings']),
            graph=policy,repair=maintenance.RepairPolicy(**CONFIG['repair']),split=job.get('split','test'),seed=CONFIG.get('environment_seed',0),
            case_version=json.dumps({'regression':ROOT.name,'role_caps':CONFIG['role_output_caps']}))
        wz7_env.verify_cleanup(trace.directory)
        grade['wz7_cleanup_verified']=True
        write(trace.directory/'grade.json',grade)
    finally:
        signal.alarm(0)

