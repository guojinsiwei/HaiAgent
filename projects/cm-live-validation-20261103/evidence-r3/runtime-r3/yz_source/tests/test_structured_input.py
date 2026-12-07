import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from python.structured_input import project_solver_input
from python.suz_agent import SUZAgent
from python.runtime import MeteredClient
from test_runtime import configuration
from test_five_roles import ScriptedRoles, screenshot
from test_external_critic import Script, config as critic_config


class StructuredInputTests(unittest.TestCase):
    def test_actual_projection_preserves_system_current_image_instruction_and_source(self):
        payload={'messages':[{'role':'system','content':'native system'},
            {'role':'assistant','content':'old action '*10000},
            {'role':'user','content':[{'type':'image_url','image_url':{'url':'old image'}}]},
            {'role':'assistant','content':'previous action'},
            {'role':'user','content':[{'type':'image_url','image_url':{'url':'current image'}},
                                      {'type':'text','text':'exact user task'}]}]}
        saved=copy.deepcopy(payload)
        guidance={'payload':{'context_management':{'mode':'hld_gui'},'memory':[{'id':'M1'}]}}
        out,stats=project_solver_input(payload,guidance,True)
        self.assertEqual(out['messages'],[payload['messages'][0],payload['messages'][-1]])
        self.assertEqual(payload,saved);self.assertEqual(stats['memory_ids'],['M1'])
        self.assertGreater(stats['native_text_chars_before'],stats['native_text_chars_after'])
        unchanged,stats=project_solver_input(payload,None,False)
        self.assertEqual(unchanged,payload);self.assertIsNone(stats)
        with self.assertRaisesRegex(ValueError,'cannot silently drop history'):
            project_solver_input(payload,None,True)

    def test_real_native_solver_and_node_bridge_use_projection_without_extra_calls(self):
        counts=[]
        for enabled in (False,True):
            with self.subTest(enabled=enabled), tempfile.TemporaryDirectory() as root:
                cfg=configuration();cfg.update(structured_context=enabled,route_window=99)
                script=ScriptedRoles();meter=MeteredClient(cfg,root,sender=script)
                agent=SUZAgent(cfg,root,client=meter)
                try:
                    with patch('urllib.request.urlopen',side_effect=AssertionError('offline only')):
                        for i in range(6):
                            result=agent.predict('inspect desktop',{'screenshot':screenshot(i)})
                            self.assertNotEqual(result[1],['FAIL'])
                            agent.record_feedback('success','GUI dispatched')
                    counts.append(len(script.calls))
                    self.assertEqual(len(agent.actions),6)
                    snap=agent.bridge.call('snapshot');self.assertEqual(len(snap['transitions']),5)
                    final=script.role_calls('solver')[-1]['payload']
                    if enabled:
                        self.assertEqual(len(final['messages']),2)
                        self.assertIn('hld_gui',json.dumps(final))
                        self.assertIn('memory_budget',json.dumps(final))
                        self.assertGreater(len(snap['guiContext']['structured']['unresolved_issues']),0)
                        audit=[json.loads(x) for x in (Path(root)/'agent.jsonl').read_text().splitlines()]
                        self.assertEqual(sum(x['event']=='structured_solver_input' for x in audit),6)
                    else:
                        self.assertGreater(len(final['messages']),2)
                        self.assertNotIn('guiContext',snap)
                    self.assertEqual(len(script.calls),len(meter.calls))
                finally:agent.close()
        self.assertEqual(counts[0],counts[1])

    def test_baseline_ignores_suz_context_switch(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=configuration();cfg.update(mode='opencua_baseline',structured_context=True)
            script=ScriptedRoles();meter=MeteredClient(cfg,root,sender=script)
            agent=SUZAgent(cfg,root,client=meter)
            try:
                for i in range(3):agent.predict('inspect desktop',{'screenshot':screenshot(i)})
                self.assertIsNone(agent.guidance)
                self.assertEqual({c['role'] for c in script.calls},{'solver'})
                self.assertGreater(len(script.role_calls('solver')[-1]['payload']['messages']),2)
                self.assertNotIn('hld_gui',json.dumps(script.calls))
            finally:agent.close()

    def test_external_critic_remains_objective_when_new_context_enabled(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=critic_config(structured_context=True);script=Script()
            meter=MeteredClient(cfg,root,sender=script);agent=SUZAgent(cfg,root,client=meter)
            try:
                with patch('urllib.request.urlopen',side_effect=AssertionError('offline only')):
                    agent.predict('inspect desktop',{'screenshot':screenshot(0)})
                    agent.record_feedback('unknown','SUBJECTIVE_SUCCESS_SENTINEL')
                    result=agent.predict('inspect desktop',{'screenshot':screenshot(1)})
                self.assertEqual(result[1],['DONE']);self.assertEqual(len(script.external),1)
                text=json.dumps(script.external[0])
                for value in ('SUBJECTIVE_SUCCESS_SENTINEL','structured_context','memory_budget','hld_gui'):
                    self.assertNotIn(value,text)
                self.assertEqual(len(meter.calls),len(script.calls))
            finally:agent.close()

    def test_staging_enables_context_without_changing_model_transport_or_budget(self):
        spec=importlib.util.spec_from_file_location('stage_context',Path('scripts/stage_critic_release.py'))
        stage=importlib.util.module_from_spec(spec);spec.loader.exec_module(stage)
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cfg=critic_config(max_steps=2147483647,max_requests=2147483647,
                max_seconds=999999999,transport='h2_stream',budget_cny=8,
                shared_budget={'total_limit_cny':800},context_memory_chars=6000)
            source=root/'input.json';source.write_text(json.dumps(cfg));dest=root/'staged'
            stage.stage(dest,source);saved=json.loads((dest/'model-config.json').read_text())
            self.assertTrue(saved['structured_context']);self.assertEqual(saved['context_memory_chars'],6000)
            self.assertEqual(saved['context_max_chars'],24000)
            for k in ('max_steps','max_requests','max_seconds','transport','budget_cny','shared_budget','solver_model','role_model'):
                self.assertEqual(saved[k],cfg[k])
            for path in ('src/gui-context.mjs','python/structured_input.py'):
                self.assertEqual((dest/path).read_bytes(),Path(path).read_bytes())


if __name__=='__main__':unittest.main()
