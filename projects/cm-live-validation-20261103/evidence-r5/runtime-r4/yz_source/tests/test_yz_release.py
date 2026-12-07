import ast,importlib.util,json,tempfile,unittest
from pathlib import Path

P=Path(__file__).resolve().parents[1]


class YZReleaseTests(unittest.TestCase):
    def test_web_stage_includes_all_new_worker_dependencies_exactly(self):
        spec=importlib.util.spec_from_file_location('stage_yz_worker',P/'scripts/stage_web_worker.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root)/'worker';result=module.stage(dest)
            for name in ['web_worker.py','browser_evidence.py','shopping_login.py']:
                self.assertEqual((dest/name).read_bytes(),(P/'integrations/webarena_verified'/name).read_bytes())
                self.assertIn(name,result['files'])
            self.assertEqual(result['version'],json.loads((P/'release-manifest.json').read_text())['version'])
            self.assertEqual(result['deployment'],'staged_only')
            with self.assertRaises(FileExistsError):module.stage(dest)

    def test_worker_retains_live_proven_login_capture_and_request_drain_hooks(self):
        source=(P/'integrations/webarena_verified/web_worker.py').read_text(encoding='utf-8')
        ast.parse(source)
        for text in ['login_shopping(page,setup,url,self.directory)',
                     'self.request_drain=RequestDrain(self.context)','finalize_browser(env)',
                     "controller_gate_directory='/transport-gate/controller'"]:
            self.assertIn(text,source)
        capture=source.index('finalize_browser(env)')
        close=source.index('env.close();env=None',capture)
        learning=source.index('accounting=finish(end_reason)',close)
        ready=source.index("status['stage']='ready_for_official_grading'",learning)
        self.assertLess(capture,close)
        self.assertLess(close,learning)
        self.assertLess(learning,ready)

    def test_release_preserves_fail_closed_example_and_evidence_boundary(self):
        config=json.loads((P/'config/example.json').read_text())
        self.assertFalse(config['allow_live'])
        self.assertEqual(config['budget_cny'],0)
        tree=ast.parse((P/'integrations/webarena_verified/browser_evidence.py').read_text(encoding='utf-8'))
        self.assertTrue(any(isinstance(n,ast.FunctionDef) and n.name=='finalize_browser' for n in tree.body))


if __name__=='__main__':unittest.main()
