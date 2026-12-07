"""Frozen OSWorld Verified experiment infrastructure, using the public SAGE runner.

No role implementations live here. Each isolated subprocess owns one native VM.
"""
import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import fcntl
from hashlib import sha256
import importlib
import importlib.machinery
import json
import os
from pathlib import Path
import random
import shutil
import signal
import subprocess
import sys
from threading import Lock
import time
import types
import urllib.request

from sage3 import Graph, OpenCUAClient, Settings, Trace
from sage3.experiment import collect, run_case
from sage3.maintenance import RepairPolicy, export
from sage3.records import write_json

ROOT = Path(__file__).resolve().parent
SURF = Path('/mnt/data3/surf3')
ENV = SURF/'osworld-verified-env-20261114'
SOURCE = ENV/'OSWorld'
STACK = SURF/'gemini-gpt-3x5-20261114/gpt-osworld-verified-20261115'
HOST = SURF/'osworld-migration-20261112'
MANIFEST_SHA = '052ced5e4360479e50732776b6648a4b394d8c06386e49764b175e90206db7e9'
TASK_COMMIT = '04718eab9327856efe8192cc58161acc7a7627e2'


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def check_pins():
    for relative,wanted in read(ROOT/'source-pins.json').items():
        if digest(ROOT/relative) != wanted:
            raise RuntimeError('deployment source changed: '+relative)
    if (ROOT/'external-pins.json').exists():
        for path,wanted in read(ROOT/'external-pins.json').items():
            if digest(path) != wanted:
                raise RuntimeError('native source changed: '+path)


def prepare():
    check_pins()
    manifest = STACK/'osworld-verified-test.json'
    if digest(manifest) != MANIFEST_SHA or read(ENV/'READY.json')['task_commit'] != TASK_COMMIT:
        raise RuntimeError('OSWorld Verified source identity changed')
    rows = [r for r in read(manifest)['heldout'] if r.get('dependency') is None]
    rows = random.Random(20261118).sample(sorted(rows,key=lambda r:(r['domain'],r['uuid'])),100)
    pins = {str(p):digest(p) for p in (manifest,ENV/'READY.json',ENV/'install.sh',
            STACK/'native_asset_cache.py',HOST/'deploy/surf_host_capacity.py',HOST/'deploy/cpu-slots.txt')}
    for row in rows:
        task = SOURCE/'evaluation_examples/examples'/row['domain']/(row['uuid']+'.json')
        proof = STACK/'surf-native'/row['uuid']/'verified.json'
        native = read(proof)
        if (digest(task) != row['task_sha256'] or native.get('task_sha256') != row['task_sha256']
                or native.get('error') or not native.get('cleaned')
                or not (native.get('live_grader_verified') is True or native.get('score_after_positive_control') == 1)):
            raise RuntimeError('native task proof missing or invalid: '+row['uuid'])
        pins.update({str(task):digest(task),str(proof):digest(proof)})
        sources = native.get('source_files') or {
            name.rsplit('.',1)[0].replace('.','/')+'.py':wanted for name,wanted in native['bundle'].items()}
        for relative,wanted in sources.items():
            path = (SOURCE/relative).resolve()
            if not path.is_relative_to(SOURCE.resolve()) or digest(path) != wanted:
                raise RuntimeError('native evaluator changed: '+relative)
            pins[str(path)] = wanted
    prep = STACK/'offline-preparation-276'
    for pattern in ('*.py','wheel-manifest.json'):
        pins.update({str(p):digest(p) for p in prep.glob(pattern)})
    selection = dict(benchmark='OSWorld Verified',task_commit=TASK_COMMIT,split='test',seed=20261118,
        selection='Uniform sample without replacement from 270 frozen heldout tasks without account dependencies; no outcome filtering or substitution.',
        tasks=rows,domains=dict(Counter(r['domain'] for r in rows)),settings=asdict(Settings()),
        graph=Graph().to_dict(),repair=asdict(RepairPolicy()),jobs=3,
        graph_learning='Disabled on these heldout test cases; five-role graph frozen.',
        scoring='Official native score. Full success requires score 1. All 100 attempts remain in denominator.',
        accounting='Five-role project, external repair assistance, actual total reported separately.',
        paid_replay=False)
    if (ROOT/'selection.json').exists():
        raise FileExistsError('selection already frozen')
    write_json(ROOT/'external-pins.json',pins)
    write_json(ROOT/'selection.json',selection)
    print(json.dumps(dict(prepared=100,domains=selection['domains'],model=selection['settings']['model'])))


def native_api():
    sys.path[:0] = [str(SOURCE),str(STACK)]
    # Keep upstream exports, importing only the evaluator modules this task needs.
    for kind in ('metrics','getters'):
        name = 'desktop_env.evaluators.'+kind
        path = SOURCE/'desktop_env/evaluators'/kind
        exports = {}
        for statement in ast.parse((path/'__init__.py').read_text()).body:
            if isinstance(statement,ast.ImportFrom) and statement.level == 1 and statement.module:
                exports.update({n.asname or n.name:(statement.module,n.name) for n in statement.names})
        package = types.ModuleType(name)
        package.__path__,package.__package__ = [str(path)],name
        package.__spec__ = importlib.machinery.ModuleSpec(name,None,is_package=True)
        def resolve(attr,exports=exports,name=name):
            if attr not in exports:
                raise AttributeError(attr)
            module,field = exports[attr]
            return getattr(importlib.import_module('.'+module,name),field)
        package.__getattr__ = resolve
        sys.modules[name] = package
    import desktop_env.desktop_env as api
    return api


class Guest:
    def __init__(self,directory):
        self.directory,self.cid,self.lease = directory,None,None
        self.name = 'sage3-osv-'+sha256(str(directory).encode()).hexdigest()[:16]

    def start_emulator(self,path,headless,os_type):
        if path != str(ENV/'Ubuntu.qcow2') or not headless or os_type != 'Ubuntu':
            raise ValueError('unexpected VM configuration')
        sys.path.insert(0,str(HOST/'deploy'))
        from surf_host_capacity import gate,inventory
        end = time.monotonic()+600
        while self.lease is None:
            memory = int(next(v.split()[1] for v in Path('/proc/meminfo').read_text().splitlines() if v.startswith('MemAvailable:')))
            io = float(Path('/proc/pressure/io').read_text().split('full avg10=')[1].split()[0])
            if memory >= 24*1024*1024 and io < 35 and shutil.disk_usage(ROOT).free >= 100*2**30:
                with gate():
                    slots,web = inventory()
                    cpus = (HOST/'deploy/cpu-slots.txt').read_text().splitlines()
                    if len(slots)+web < 36:
                        for slot in reversed(range(min(36,len(cpus)))):
                            if slot in slots:
                                continue
                            lease = (HOST/f'webgames-53-20261114/capacity-{slot}.lock').open('a')
                            try:
                                fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
                            except BlockingIOError:
                                lease.close()
                                continue
                            self.lease = lease
                            break
            if self.lease is None:
                if time.monotonic() >= end:
                    raise TimeoutError('shared host resource admission timeout')
                time.sleep(5)
        args = ['docker','run','-d','--name',self.name,'--label','experiment=osworld-verified-env-20261114',
                '--label','io.surf3.osworld=migration-20261112','--label',f'io.surf3.osworld.slot={slot}',
                '--label','sage.experiment='+str(ROOT),'--cpuset-cpus',cpus[slot],
                '--device','/dev/kvm','--cap-add','NET_ADMIN','-e','NETWORK=user','-e','USER_PORTS=5000,9222,8080',
                '--cpus','4','--memory','8g','-e','RAM_SIZE=6G','-e','CPU_CORES=4','-e','DISK_SIZE=32G',
                '-e','BOOT=http://example.com/image.iso','-v',str(ENV/'Ubuntu.qcow2')+':/System.qcow2:ro',
                '-v',str(ENV/'install.sh')+':/run/install.sh:ro']
        for port in (5000,9222,8080,8006):
            args += ['-p',f'127.0.0.1::{port}']
        try:
            self.cid = subprocess.check_output(args+[read(ENV/'READY.json')['image']],text=True).strip()
            write_json(self.directory/'container.json',dict(id=self.cid,name=self.name,slot=slot))
            self.ports = [int(subprocess.check_output(['docker','port',self.cid,str(p)+'/tcp'],text=True).strip().split(':')[-1])
                          for p in (5000,9222,8006,8080)]
            end = time.monotonic()+420
            while time.monotonic() < end:
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{self.ports[0]}/screenshot',timeout=8) as reply:
                        png = reply.read()
                    if png.startswith(b'\x89PNG\r\n\x1a\n') and len(png)>4000:
                        return
                except OSError:
                    pass
                time.sleep(2)
            raise TimeoutError('Verified guest screenshot timeout')
        except BaseException:
            self.close()
            raise

    def get_ip_address(self,path):
        return ':'.join(['127.0.0.1',*map(str,self.ports)])

    def stop_emulator(self,path):
        self.close()

    def close(self):
        if self.cid:
            info = json.loads(subprocess.check_output(['docker','inspect',self.cid],text=True))[0]
            if info['Name'] != '/'+self.name or info['Config']['Labels'].get('sage.experiment') != str(ROOT):
                raise RuntimeError('container ownership differs')
            with (self.directory/'container.log').open('wb') as log:
                subprocess.run(['docker','logs','--tail','100',self.cid],stdout=log,stderr=log)
            subprocess.run(['docker','stop',self.cid],check=True,stdout=subprocess.DEVNULL,timeout=90)
            subprocess.run(['docker','rm','-v',self.cid],check=True,stdout=subprocess.DEVNULL,timeout=60)
            self.cid = None
        if self.lease is not None:
            self.lease.close()
            self.lease = None
        write_json(self.directory/'cleanup.json',dict(cleaned=True,at=time.time()))


def worker(ident,preflight=False):
    check_pins()
    selection = read(ROOT/'selection.json')
    row = next(r for r in selection['tasks'] if r['uuid'] == ident)
    task_path = SOURCE/'evaluation_examples/examples'/row['domain']/(ident+'.json')
    raw = read(task_path)
    trace = Trace(ROOT/('preflight' if preflight else 'measured')/ident)
    api = native_api()
    sys.path.insert(0,str(STACK/'offline-preparation-276'))
    from prepared_runtime import enable
    enable(STACK,SOURCE,ident,task_path)
    from native_asset_cache import pairs,seed
    guest = Guest(trace.directory)
    api.create_vm_manager_and_provider = lambda *a,**kw:(None,guest)
    def create_desktop(task):
        if pairs(task,include_all=True):
            seed(trace.directory,ENV/'assets',task,include_all=True)
        try:
            os.chdir(SOURCE)
            desktop = api.DesktopEnv(provider_name='docker',path_to_vm=str(ENV/'Ubuntu.qcow2'),action_space='pyautogui',
                require_a11y_tree=False,require_terminal=False,headless=True,recording_update='off',
                cache_dir=str(trace.directory/'cache'),screen_size=(1920,1080))
            if task['id']=='b4f95342-463e-4179-8c3f-193cd7241fb2':
                from recreation_navigation import bind
                import recreation_navigation
                proof=read(STACK/'surf-native'/task['id']/'verified.json')['recreation_navigation']
                if digest(recreation_navigation.__file__)!=proof['adapter_sha256']:
                    raise RuntimeError('Recreation adapter differs from native proof')
                reset=desktop.reset
                def checked_reset(*args,**kwargs):
                    observation=reset(*args,**kwargs)
                    bind(desktop,trace.directory)
                    return observation
                desktop.reset=checked_reset
            return desktop
        except BaseException:
            guest.close()
            raise
    def deadline(*_):
        raise TimeoutError('native episode wall-clock deadline')
    signal.signal(signal.SIGALRM,deadline)
    signal.signal(signal.SIGTERM,deadline)
    signal.alarm(7800)
    try:
        if preflight:
            from sage3.osworld import OSWorldEnvironment
            desktop = create_desktop(raw)
            try:
                observation = desktop.reset(task_config=raw)
                env = OSWorldEnvironment(desktop,observation,trace)
                env.step('pyautogui.moveTo(100,100)')
                _,_,done,_ = env.step('DONE')
                score = desktop.evaluate()
                if not done or not isinstance(score,(int,float)) or not 0<=score<=1:
                    raise RuntimeError('native completion or evaluator failed')
                write_json(trace.directory/'verified.json',dict(task=ident,task_sha256=digest(task_path),
                    benchmark='OSWorld Verified',model_calls=0,done=done,score=score))
            finally:
                desktop.close()
        else:
            settings = Settings(**selection['settings'])
            def create_model(task):
                key = (HOST/'home/osworld-v2-batch-20261111/secrets/taotoken-key').read_text().strip()
                return OpenCUAClient(base_url='https://api.taotoken.net/token/v1',api_key=key,settings=settings)
            grade = run_case(raw,create_desktop,create_model,trace=trace,settings=settings,
                graph=Graph.from_dict(selection['graph']),repair=RepairPolicy(**selection['repair']),split='test',
                case_version=json.dumps(dict(benchmark='OSWorld Verified',commit=TASK_COMMIT,
                    task_sha256=row['task_sha256'],vm_sha256=read(ENV/'READY.json')['vm_sha256'])))
            grade.update(benchmark='OSWorld Verified',domain=row['domain'],task_sha256=row['task_sha256'])
            write_json(trace.directory/'grade.json',grade)
            print(json.dumps(grade),flush=True)
    finally:
        signal.alarm(0)
        guest.close()


def batch():
    check_pins()
    selection = read(ROOT/'selection.json')
    (ROOT/'measured').mkdir(exist_ok=False)
    write_json(ROOT/'batch-start.json',dict(pid=os.getpid(),at=time.time(),tasks=len(selection['tasks']),jobs=selection['jobs'],
        model=selection['settings']['model'],maintenance=selection['repair'],source_sha256=digest(ROOT/'source-pins.json')))
    collector = Lock()
    def one(row):
        ident = row['uuid']
        if (ROOT/'USER-STOP').exists():
            return
        with (ROOT/(ident+'.log')).open('x') as log:
            child = subprocess.run([sys.executable,'-Bu',__file__,'--one',ident],stdout=log,stderr=log)
        if child.returncode:
            write_json(ROOT/'worker-errors'/f'{ident}.json',dict(task=ident,returncode=child.returncode,paid_replay=False))
            directory = ROOT/'measured'/ident
            directory.mkdir(exist_ok=True)
            grade_path = directory/'grade.json'
            grade = read(grade_path) if grade_path.exists() else dict(task_id=ident,score=None)
            grade.update(previous_status=grade.get('status'),status='worker_error',
                         task_sha256=row['task_sha256'],returncode=child.returncode,elapsed_seconds=None)
            write_json(grade_path,grade)
        with collector:
            collect(ROOT)
    (ROOT/'worker-errors').mkdir()
    with ThreadPoolExecutor(selection['jobs']) as pool:
        list(pool.map(one,selection['tasks']))
    export(ROOT/'measured',ROOT/'repair-cases.jsonl')
    report = collect(ROOT)
    write_json(ROOT/'batch-finish.json',dict(at=time.time(),completed=report['completed'],selected=len(selection['tasks'])))
    print(json.dumps(dict(completed=report['completed'],scored=report['scored'],success=report['full_successes'])),flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--prepare',action='store_true')
    mode.add_argument('--one')
    mode.add_argument('--preflight')
    mode.add_argument('--batch',action='store_true')
    mode.add_argument('--repair-batch',type=Path)
    args = parser.parse_args()
    if args.prepare:
        prepare()
    elif args.one or args.preflight:
        worker(args.one or args.preflight,bool(args.preflight))
    elif args.repair_batch:
        from surf_verified_repair import batch as repair_batch
        repair_batch(args.repair_batch)
    else:
        batch()
