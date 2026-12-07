"""Native workflow evaluation with deterministic synthetic transport; zero API/GUI."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

from test_evaluation_runner import ROOT,TEMP,ANSWER,request,factory,runner,archive_native_monitor_request,ControllerBridge,refresh_fixture

GRAPH={'schema_version':1,'hook':'before_solver','entry':'review','max_steps':3,'max_role_calls':1,
       'nodes':[{'id':'review','type':'role','role':'monitor','on_success':'done','on_failure':'done'},
                {'id':'done','type':'end'}]}

def workflow_request(directory, graph=GRAPH):
    def with_contract(*args,**kwargs):
        bridge=ControllerBridge(*args,**kwargs)
        native_call=bridge.call;ready=False
        def call(op,**values):
            nonlocal ready
            result=native_call(op,**values)
            if op=='observe' and not ready:
                ready=True
                native_call('context',role='critic',stage='plan')
                native_call('apply',role='critic',stage='plan',value={'obligations':[
                    {'id':'G1','quote':'Inspect the editor','predicate':'editor inspected'}]})
            return result
        bridge.call=call
        return bridge
    with patch('test_evaluation_runner.ControllerBridge',side_effect=with_contract):
        req=request(directory)
    req['case']['intervention_scope']='workflow'
    req['version']['workflow']=copy.deepcopy(graph)
    # Obtain the same native version hash that the registry/runtime validate.
    code="import {configId} from './yz_source/src/collaboration-experience.mjs'; console.log(configId([],null,JSON.parse(process.argv[1])));"
    req['version']['policy_id']=subprocess.run(['node','--input-type=module','-e',code,json.dumps(graph)],
        cwd=ROOT,capture_output=True,text=True,check=True).stdout.strip()
    return req

class WorkflowEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=TEMP);self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        shim=types.SimpleNamespace(OpenCUAAgent=object,project_coordinate_to_absolute_scale=lambda *args:None)
        self.p=patch('python.upstream.load_official',return_value=shim);self.p.start();self.addCleanup(self.p.stop)

    def test_workflow_executes_native_extra_role_and_stops_before_solver(self):
        req=workflow_request(self.directory);captured=[]
        runner.evaluate(req,meter_factory=factory([json.dumps(ANSWER)]*2,captured))
        result=json.loads((Path(req['output_dir'])/'gate.json').read_bytes())
        self.assertTrue(result['accepted']);self.assertEqual(len(captured),2)
        self.assertEqual(result['workflow']['operations'],[{'role':'monitor'}])
        self.assertTrue(result['workflow']['completed']);self.assertTrue(result['workflow']['stopped_before_gui'])
        ledger=json.loads((Path(req['output_dir'])/'ledger.json').read_bytes())
        self.assertEqual(ledger['provenance'],'synthetic')

    def test_null_graph_keeps_single_native_role(self):
        req=workflow_request(self.directory,None);captured=[]
        runner.evaluate(req,meter_factory=factory([json.dumps(ANSWER)],captured))
        gate=json.loads((Path(req['output_dir'])/'gate.json').read_bytes())
        self.assertTrue(gate['accepted']);self.assertEqual(len(captured),1)
        self.assertEqual(gate['workflow']['operations'],[])

    def test_old_scope_cannot_evaluate_workflow(self):
        req=workflow_request(self.directory);req['case']['intervention_scope']='collaboration'
        with self.assertRaisesRegex(ValueError,'workflow evaluation requires'):
            runner.validate_request(req)

    def test_free_preflight_records_actual_admitted_prefix(self):
        req=workflow_request(self.directory)
        archive_native_monitor_request(req)
        source=Path(req['case']['fixture_dir'])
        (source/'workflow-prefix.json').write_text(json.dumps([{'role':'monitor','output':json.dumps(ANSWER)}]))
        refresh_fixture(source)
        req['allow_live']=True
        output=Path(req['output_dir']);output.mkdir()
        from python.coverage_preflight import preflight
        value=preflight(req)
        self.assertEqual(value['model_calls'],0)
        prefix=json.loads((output/'workflow-preflight.json').read_bytes())
        self.assertEqual(prefix['next_operation']['role'],'monitor')
        self.assertNotIn('graph_hash',prefix)

    def test_native_entry_mismatch_stops_before_any_model_call(self):
        req=workflow_request(self.directory);output=Path(req['output_dir']);output.mkdir()
        prepared=runner.prepare_local_input(req,output)
        prepared['payload']['temperature']=.5
        class ForbiddenMeter:
            def complete(self,*args):raise AssertionError('model must not be called')
        from python.runtime import RunStop
        try:
            with self.assertRaisesRegex(RunStop,'differs from verified'):
                runner.run_frozen_workflow(prepared,output,ForbiddenMeter())
        finally:prepared['bridge'].close()

    def test_preflight_requires_archived_outputs_to_reach_hook(self):
        req=workflow_request(self.directory);archive_native_monitor_request(req);req['allow_live']=True
        Path(req['output_dir']).mkdir()
        from python.coverage_preflight import preflight
        with self.assertRaisesRegex(ValueError,'workflow-prefix.json'):
            preflight(req)

if __name__=='__main__':unittest.main()
