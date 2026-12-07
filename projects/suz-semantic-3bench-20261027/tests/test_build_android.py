"""Offline build and generated-launcher regression tests; no Docker/API traffic."""
import contextlib
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('android_builder', ROOT / 'build_android.py')
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) if isinstance(value, (dict, list)) else value, encoding='utf-8')


WORKER = """import argparse
def run(env, cfg, directory):
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode',choices=['opencua_baseline','suz'])
    verify_runtime(directory)
    obs=env.reset()
    receipt={'setup_once':True}
    cfg.update(budget_cny=8,shared_budget={'total_limit_cny':4128,'bucket_limit_cny':8})
    return env.evaluate()
"""


class AndroidBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = ROOT / 'runs/test-tmp'
        temporary.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temporary)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name) / 'baseline'
        self.campaign = Path(self.temp.name) / 'campaign'
        self.origin = self.base / 'androidworld-repair3'
        self.target = self.campaign / 'environments/androidworld'
        write(self.base / 'repair2/fresh-plan.json', {'tasks': [
            {'benchmark':'androidworld', 'root':str(self.origin)}]})
        write(self.base / 'repair2/run_one.py', "ANDROID='androidworld-repair3'\n")
        write(self.base / 'repair2/runtime_guard.py', "CONTROL='shared-existing-control'\n")
        # The nonexistent secret proves preparation never opens it.
        write(self.origin / 'launch.py', "from pathlib import Path\nANDROID='pinned-image'\nSECRET=Path('/unopened-test-key')\n")
        for name in builder.REQUIRED:
            write(self.origin / 'harness' / name, WORKER if name == 'worker.py' else '# unchanged runtime\n')
        write(self.origin / 'runs/old-history.txt', 'must stay upstream')
        files = {}
        for name in ['src/semantic-trace.mjs', 'src/controller.mjs', 'src/rpc.mjs', 'src/snapshot-file.mjs', 'python/suz_agent.py']:
            data = '# fixture\n' if name.endswith('.py') else '// fixture\n'
            write(self.campaign / 'SUZ' / name, data)
            files[name] = builder.sha(self.campaign / 'SUZ' / name)
        write(self.campaign / 'source-lock.json', {'files':files})
        write(self.campaign / 'model-config.json', {'model':'fixture-model', 'api_key_env':'SUZ_API_KEY'})
        write(self.campaign / 'runtime_preflight.py', 'def verify_runtime(directory):\n    return {"live_model_calls":0}\n')
        self.manifest = {'tasks':[]}
        for number in range(50):
            name = f'tasks/android-{number}.json'
            path = self.campaign / 'cohorts/androidworld' / name
            write(path, {'id':f'android-{number}', 'instruction':'fixture', 'task_class':'fixture',
                         'params':{'seed':number + 100}, 'max_steps':40})
            self.manifest['tasks'].append({'path':name, 'sha256':builder.sha(path)})
        write(self.campaign / 'cohorts/androidworld/manifest.json', self.manifest)

    def build(self):
        return builder.build(self.campaign, self.base)

    def test_build_preserves_inputs_and_freezes_new_contract(self):
        before = {str(p.relative_to(self.base)):builder.sha(p) for p in self.base.rglob('*') if p.is_file()}
        receipt = self.build()
        self.assertEqual(receipt['tasks'], 50)
        self.assertEqual(receipt['total_limit_cny'], 1200)
        self.assertFalse(receipt['deployed'])
        worker = (self.target / 'harness/worker.py').read_text()
        self.assertIn("choices=['suz']", worker)
        self.assertIn("verify_runtime(directory/'runtime')", worker)
        self.assertIn("'total_limit_cny':1200", worker)
        self.assertNotIn('4128', worker)
        self.assertEqual(worker.count('env.reset()'), 1)
        for row in self.manifest['tasks']:
            self.assertEqual(builder.sha(self.target / row['path']), row['sha256'])
        self.assertEqual((self.target / 'runtime_guard.py').read_bytes(), (self.base / 'repair2/runtime_guard.py').read_bytes())
        self.assertEqual(builder.sha(self.target / 'source-lock.json'), builder.sha(self.campaign / 'source-lock.json'))
        self.assertEqual(before, {str(p.relative_to(self.base)):builder.sha(p) for p in self.base.rglob('*') if p.is_file()})
        self.assertFalse((self.target / 'runs').exists())
        self.assertTrue((self.target / 'SUZ').is_dir())
        self.assertFalse((self.target / 'SUZ').is_symlink())
        self.assertEqual(list((self.target / 'SUZ').iterdir()), [])
        self.assertFalse((self.campaign / 'accounting/budget.sqlite').exists())
        self.assertEqual(builder.read(self.target / 'model-config.json')['coordinate_type'], 'absolute')

    def test_refuse_overwrite_existing_environment(self):
        self.build()
        write(self.target / 'preserve.txt', 'existing history')
        with self.assertRaises(FileExistsError): self.build()
        self.assertEqual((self.target / 'preserve.txt').read_text(), 'existing history')

    def test_source_plan_revision_mismatch(self):
        write(self.base / 'repair2/fresh-plan.json', {'tasks':[{'benchmark':'androidworld', 'root':str(self.base / 'androidworld-repair2')}]})
        with self.assertRaisesRegex(ValueError, 'repair3'): self.build()
        self.assertFalse(self.target.exists())

    def test_double_reset_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'single-setup'):
            builder.worker_source(WORKER.replace('obs=env.reset()', 'obs=env.reset(); env.reset()'))

    def test_source_lock_mismatch_blocks_build(self):
        write(self.campaign / 'SUZ/src/controller.mjs', '// tampered\n')
        with self.assertRaisesRegex(ValueError, 'source lock mismatch'): self.build()
        self.assertFalse(self.target.exists())

    def test_task_escape_and_task_hash_mismatch(self):
        self.manifest['tasks'][0]['path'] = '../outside.json'
        write(self.campaign / 'cohorts/androidworld/manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'inside'): self.build()
        self.manifest['tasks'][0]['path'] = 'tasks/android-0.json'
        self.manifest['tasks'][0]['sha256'] = '0' * 64
        write(self.campaign / 'cohorts/androidworld/manifest.json', self.manifest)
        with self.assertRaisesRegex(ValueError, 'Frozen task hash'): self.build()
        self.assertFalse(self.target.exists())

    def test_credentials_in_config_rejected(self):
        write(self.campaign / 'model-config.json', {'api_key':'fixture-not-a-key'})
        with self.assertRaisesRegex(ValueError, 'credentials'): self.build()

    def fake_launcher(self):
        self.build()
        calls = []
        docker = types.ModuleType('docker')
        docker.from_env = lambda **kw: types.SimpleNamespace(images=types.SimpleNamespace(get=lambda name:types.SimpleNamespace(id='sha256:fixture')))
        docker_types = types.ModuleType('docker.types')
        docker_types.Mount = lambda **kw: kw
        cpu = types.ModuleType('cpu_contract')
        cpu.validate_cpu_host = lambda cfg: self.assertEqual(cfg, {})
        guard = types.ModuleType('runtime_guard')
        guard.install_docker_reads = lambda: None
        guard.startup_slot = lambda key:contextlib.nullcontext()
        def create(client, image, **options):
            calls.append(options)
            output = Path(next(path for path, value in options['volumes'].items() if value['bind'] == '/output'))
            preflight = '--preflight' in options['command']
            write(output / 'worker-status.json', {'stage':'preflight_passed' if preflight else 'completed'})
            write(output / 'result.json', {'passed':True,'model_calls':0,'official_score':0.0} if preflight else {'official_score':1.0})
            return types.SimpleNamespace(name=options['name'], attrs={'HostConfig':{}}, image=types.SimpleNamespace(id='sha256:fixture'), reload=lambda:None, status='exited')
        guard.create_named = create
        guard.start_known = lambda worker:None
        guard.wait_exit = lambda worker, timeout:{'StatusCode':0}
        guard.cleanup = lambda worker, output:None
        modules = {'docker':docker, 'docker.types':docker_types, 'cpu_contract':cpu, 'runtime_guard':guard}
        spec = importlib.util.spec_from_file_location('generated_android_launch', self.target / 'launch.py')
        module = importlib.util.module_from_spec(spec)
        original_path = list(sys.path)
        try:
            with patch.dict(sys.modules, modules): spec.loader.exec_module(module)
        finally:
            sys.path[:] = original_path
        return module, calls

    def test_real_launcher_flow_preflight_paid_mounts_and_replay(self):
        launch, calls = self.fake_launcher()
        path = self.target / 'tasks/android-0.json'
        result = launch.trial('androidworld', path, preflight=True)
        self.assertEqual(result['status'], 'preflight_passed')
        self.assertTrue(builder.read(self.target / 'ready-androidworld.json')['passed'])
        self.assertEqual(len(calls), 1)
        self.assertNotIn('/secret/api-key', [v['bind'] for v in calls[0]['volumes'].values()])
        mounts = calls[0]['mounts']
        self.assertEqual({m['target'] for m in mounts}, {'/campaign/SUZ','/opt/SUZ'})
        self.assertTrue(all(m['read_only'] and m['source'] == str(self.campaign / 'SUZ') for m in mounts))
        self.assertEqual(calls[0]['runtime'], 'runc')
        self.assertEqual(calls[0]['devices'], ['/dev/kvm:/dev/kvm:rwm'])
        self.assertEqual(launch.trial('androidworld', path, preflight=True)['status'], 'preflight_passed')
        self.assertEqual(len(calls), 1)
        result = launch.trial('androidworld', path)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(calls[1]['volumes'][str(self.campaign / 'accounting')]['bind'], '/accounting')
        self.assertEqual(calls[1]['volumes']['\\unopened-test-key' if sys.platform == 'win32' else '/unopened-test-key']['mode'], 'ro')
        self.assertEqual((self.target / 'runs/androidworld/suz/android-0/task.json').read_bytes(), path.read_bytes())
        with self.assertRaisesRegex(RuntimeError, 'refusing replay'): launch.trial('androidworld', path)
        self.assertEqual(len(calls), 2)

    def test_launcher_rejects_stale_gate_and_outside_task_before_start(self):
        launch, calls = self.fake_launcher()
        path = self.target / 'tasks/android-0.json'
        write(self.target / 'ready-androidworld.json', {'passed':True,'fingerprint':'stale'})
        with self.assertRaisesRegex(RuntimeError, 'stale'): launch.trial('androidworld', path)
        with self.assertRaisesRegex(ValueError, 'outside'): launch.trial('androidworld', self.target / 'other.json')
        self.assertEqual(calls, [])
        self.assertFalse((self.target / 'runs').exists())


if __name__ == '__main__': unittest.main()
