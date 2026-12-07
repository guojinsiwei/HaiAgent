"""Real Node/native parser with synthetic sender; no paid calls or GUI actions."""
import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'yz_source'))
TEMP=ROOT/'.test-tmp';TEMP.mkdir(exist_ok=True)
if os.name=='nt' and 'fcntl' not in sys.modules:
    shim=types.ModuleType('fcntl')
    def forbidden(*args,**kwargs):raise AssertionError('Linux accounting locking cannot run in this test')
    shim.flock,shim.LOCK_EX,shim.LOCK_UN=forbidden,2,8
    sys.modules['fcntl']=shim
from python import evaluation_runner as runner
from python.runtime import ControllerBridge

IMAGE='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='
BASE={'structured_context':True,'adaptive_recovery':True,'active_verification':False,'route_feedback':False,
      'role_model':'synthetic-role','solver_model':'synthetic-solver','max_output_tokens':2048,'max_input_tokens':10000,
      'max_requests':4,'budget_cny':1,'input_cny_per_million':1,'output_cny_per_million':1,'max_seconds':60,
      'allow_live':False,'transport_recoveries':0}
PLANNER={'task_model':{'problem':'Inspect the editor','environment':'editor','unknowns':[]},
         'new_routes':[{'id':'N1','hypothesis':'Inspect the editor','mechanism':'Inspect menu','target':'editor',
                        'steps':['inspect menu','verify visible result'],'progress_signal':'menu visible','abandon_when':'menu unavailable','evidence_ids':[]}],
         'evaluations':[{'route_id':'N1','suitability':.9,'disposition':'retain','reason':'inspect','evidence_ids':[]}],
         'evidence_ids':[],'reason':'editor visible'}
def snapshot_fixture(directory, planner_initial=False):
    source=directory/'fixture';source.mkdir()
    (source/'config.json').write_text(json.dumps(BASE))
    bridge=ControllerBridge(source,'evaluation-unit-task','Inspect the editor',BASE)
    try:
        bridge.call('observe',value={'base64':IMAGE})
        if not planner_initial:
            bridge.call('context',role='planner')
            bridge.call('apply',role='planner',value=PLANNER)
            bridge.call('propose',value={'actions':['WAIT'],'description':'Wait for visible editor state'})
            bridge.call('observe',value={'base64':IMAGE,'receipt':{'status':'unknown','publicMessage':'Synthetic observation'}})
    finally:bridge.close()
    files={str(p.relative_to(source)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
           for p in source.rglob('*') if p.is_file()}
    (source/'freeze.json').write_text(json.dumps({'files':files}))
    return source

def request(directory, role='monitor'):
    source=snapshot_fixture(directory,planner_initial=role=='planner')
    lock=json.loads(subprocess.run(['node',str(ROOT/'cli.mjs'),'lock'],capture_output=True,text=True,check=True).stdout)
    return {'schema_version':1,'case':{'case_id':'synthetic-monitor','task_id':'evaluation-unit-task','kind':'normal',
        'role':role,'fixture_dir':str(source),'expect':{'checks':[{'path':'answer.latest_action.outcome','equals':'uncertain'}]}},
        'task_level':False,'arm':'candidate','version':{'id':'a'*64,'policy_id':hashlib.sha256(b'[]').hexdigest(),'experiences':[]},
        'runtime_sha256':lock['sha256'],'output_dir':str(directory/'result'),'budget_cny':1,'allow_live':False,
        'node':'node','base_dir':str(directory)}

ANSWER={'verdict':'uncertain','reason':'Persistence unverified','evidence_ids':['E1'],'memories':[],
        'latest_action':{'evidence_id':'E1','outcome':'uncertain','reason':'No new visible result','next_step':'Inspect menu'}}
def factory(outputs, captured=None):
    items=iter(outputs)
    def create(cfg, directory):
        def sender(payload):
            if captured is not None:captured.append(copy.deepcopy(payload))
            return {'usage':{'prompt_tokens':10,'completion_tokens':10},
                    'choices':[{'finish_reason':'stop','message':{'content':next(items)}}]}
        return runner.make_meter(cfg,directory,sender=sender)
    return create


def refresh_fixture(source):
    files={str(p.relative_to(source)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
           for p in source.rglob('*') if p.is_file() and p.name!='freeze.json'}
    (source/'freeze.json').write_text(json.dumps({'files':files}))


def archive_native_monitor_request(req, observation_sync=None):
    """Capture the actual SUZAgent._role input before any model call, independently of the adapter."""
    from python.suz_agent import SUZAgent
    source=Path(req['case']['fixture_dir']);cfg=json.loads((source/'config.json').read_bytes())
    bridge=runner.FrozenBridge(req,source);captured=[]
    class Captured(BaseException):pass
    class Client:
        def complete(self,role,payload):
            captured.append(copy.deepcopy(payload));raise Captured()
    agent=object.__new__(SUZAgent)
    agent.mode='suz';agent.config=cfg;agent.bridge=bridge;agent.observation_sync=observation_sync
    agent.adaptive_recovery=cfg['adaptive_recovery'];agent.failed_role_frames=set()
    agent.max_tokens=cfg.get('initial_output_tokens',cfg['max_output_tokens']);agent.client=Client()
    try:
        try:agent._role('monitor')
        except Captured:pass
    finally:bridge.close()
    assert len(captured)==1
    (source/'payload.json').write_text(json.dumps(captured[0]))
    (source/'agent-state.json').write_text(json.dumps({'observation_sync':observation_sync}))
    refresh_fixture(source)
    return captured[0]

class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=TEMP);self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        # repair_feedback only needs native functions; optional vendor solver is unused.
        official=types.SimpleNamespace(OpenCUAAgent=object,project_coordinate_to_absolute_scale=lambda *args:None)
        self.patch=patch('python.upstream.load_official',return_value=official);self.patch.start();self.addCleanup(self.patch.stop)

    def startup_task(self,frames,refreshed=None):
        from PIL import Image
        black_stream=io.BytesIO();Image.new('RGB',(32,32)).save(black_stream,format='PNG')
        black=black_stream.getvalue()
        colorful=Image.new('RGB',(32,32));colorful.putdata([(x*7%256,x*11%256,x*17%256) for x in range(1024)])
        ready_stream=io.BytesIO();colorful.save(ready_stream,format='PNG');ready=ready_stream.getvalue()
        colorful=colorful.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        refreshed_stream=io.BytesIO();colorful.save(refreshed_stream,format='PNG');other=refreshed_stream.getvalue()
        images={'black':black,'ready':ready,'other':other};events=[];observed=[];constructor=[]
        req=request(self.directory);req['task_level']=True
        task=self.directory/'task.json';task.write_text(json.dumps({'id':'evaluation-unit-task','instruction':'Inspect editor'}))
        cfg=self.directory/'task-config.json';cfg.write_text(json.dumps(BASE))
        req['case']={'case_id':'startup-task','task_id':'evaluation-unit-task','task_file':str(task),
            'config_file':str(cfg),'environment':{'provider_name':'docker','path_to_vm':'synthetic-only',
            'startup_readiness':{'timeout_seconds':10,'interval_seconds':2,'stable_frames':3}},'interaction_authorized':True}
        sequence=iter(frames);last=frames[-1]
        class Environment:
            def __init__(self,**kwargs):constructor.append(kwargs)
            def reset(self,**kwargs):events.append('reset');return {'screenshot':black}
            def get_screenshot(self):
                events.append('observe');return images[next(sequence,last)]
            def step(self,action,*args,**kwargs):
                events.append('sentinel');assert action=='DONE';return {'screenshot':ready},0,True,{}
            def evaluate(self):events.append('official_grade');return 1
            def close(self):events.append('env_close')
        class Gate:
            enabled=True
            def __init__(self,*args):pass
            def observe(self,env,obs,**kwargs):
                return {**obs,'screenshot':images[refreshed]} if refreshed else obs
        class Agent:
            max_steps=1
            def __init__(self,config,directory,client,node):self.client,self.config=client,config
            def predict(self,instruction,observation,**kwargs):
                events.append('predict');observed.append(observation['screenshot'])
                self.client.complete('solver',{'model':'synthetic-solver','messages':[],'max_tokens':100})
                return '',['DONE'],{'suz_status':'visually_accepted'}
            def finish_task(self,reason):events.append('seal')
            def close(self):events.append('agent_close')
        elapsed=[0.]
        self.clock_patch=patch.object(runner.time,'monotonic',side_effect=lambda:elapsed[0])
        self.sleep_patch=patch.object(runner.time,'sleep',side_effect=lambda seconds:elapsed.__setitem__(0,elapsed[0]+seconds))
        for item in (self.clock_patch,self.sleep_patch,patch('python.run_osworld.ObservationGate',Gate),
                     patch('python.run_osworld.guarded_evaluate',side_effect=lambda env,seconds:env.evaluate())):
            item.start();self.addCleanup(item.stop)
        return req,Environment,Agent,events,observed,constructor,images

    def test_real_controller_monitor_bundle_is_synthetic_and_expectation_not_sent(self):
        req=request(self.directory);captured=[]
        result=runner.evaluate(req,meter_factory=factory([json.dumps(ANSWER)],captured))
        self.assertEqual(result['calls'],1);self.assertTrue(result['settled'])
        out=Path(req['output_dir']);ledger=json.loads((out/'ledger.json').read_text())
        gate=json.loads((out/'gate.json').read_text())
        self.assertEqual(ledger['provenance'],'synthetic');self.assertTrue(gate['accepted'])
        self.assertEqual(gate['quality_score'],1)
        self.assertNotIn('expect',json.loads(captured[0]['messages'][1]['content'][0]['text']))
        final=json.loads((out/'final-controller.json').read_text())
        self.assertEqual(len(final['transitions']),1)
        bundle=json.loads((out/'bundle.json').read_text())
        for descriptor in bundle.values():
            self.assertEqual(hashlib.sha256((out/descriptor['path']).read_bytes()).hexdigest(),descriptor['sha256'])

    def test_native_error_gets_one_same_input_repair_and_all_calls_accounted(self):
        req=request(self.directory);captured=[]
        result=runner.evaluate(req,meter_factory=factory(['{}',json.dumps(ANSWER)],captured))
        self.assertEqual(result['calls'],2)
        self.assertEqual(captured[0]['messages'][:2],captured[1]['messages'][:2])
        report=json.loads((Path(req['output_dir'])/'local-result.json').read_text())
        self.assertEqual(len(report['protocol_errors']),1);self.assertTrue(report['accepted'])

    def test_real_controller_planner_routes_are_applied_without_gui_execution(self):
        req=request(self.directory,role='planner')
        req['case']['expect']={'checks':[{'path':'answer.task_model.environment','equals':'editor'}]}
        runner.evaluate(req,meter_factory=factory([json.dumps(PLANNER)]))
        out=Path(req['output_dir']);gate=json.loads((out/'gate.json').read_text())
        state=json.loads((out/'final-controller.json').read_text())
        self.assertTrue(gate['accepted']);self.assertEqual(gate['quality_score'],1)
        self.assertEqual(state['transitions'],[]);self.assertIsNone(state['pendingAction'])

    def test_gate_acceptance_does_not_override_failed_independent_expectation(self):
        req=request(self.directory);req['case']['expect']['checks'][0]['equals']='effective'
        runner.evaluate(req,meter_factory=factory([json.dumps(ANSWER)]))
        gate=json.loads((Path(req['output_dir'])/'gate.json').read_text())
        self.assertTrue(gate['accepted']);self.assertTrue(gate['false_accept']);self.assertEqual(gate['quality_score'],0)

    def test_invalid_outputs_remain_native_rejections(self):
        req=request(self.directory)
        runner.evaluate(req,meter_factory=factory(['{}','{}']))
        gate=json.loads((Path(req['output_dir'])/'gate.json').read_text())
        self.assertFalse(gate['accepted']);self.assertFalse(gate['false_accept']);self.assertEqual(gate['quality_score'],0)

    def test_no_authorization_does_not_make_calls(self):
        req=request(self.directory)
        with self.assertRaisesRegex(ValueError,'allow_live'):
            runner.evaluate(req)
        account=json.loads((Path(req['output_dir'])/'accounting.json').read_text())
        self.assertEqual(account,{'settled':True,'cost':0,'calls':0})

    def test_worker_transport_files_allow_cli_preflight_and_failed_run_cannot_restart(self):
        req=request(self.directory);out=Path(req['output_dir']);out.mkdir()
        transport=out/'runner-request.json';transport.write_text(json.dumps(req))
        (out/'runner.stdout.log').touch();(out/'runner.stderr.log').touch()
        result=subprocess.run([sys.executable,str(ROOT/'yz_source/python/evaluation_runner.py'),'--request',str(transport)],
                              capture_output=True,text=True)
        self.assertEqual(result.returncode,1);self.assertIn('allow_live',result.stderr)
        self.assertEqual(json.loads((out/'accounting.json').read_text())['cost'],0)
        with self.assertRaisesRegex(ValueError,'fresh output'):
            runner.evaluate(req,meter_factory=factory([json.dumps(ANSWER)]))

    def test_subprocess_invalid_role_records_zero_cost_without_budget_loss(self):
        req=request(self.directory);req['case']['role']='unsupported'
        out=Path(req['output_dir']);out.mkdir()
        transport=out/'runner-request.json';transport.write_text(json.dumps(req))
        result=subprocess.run([sys.executable,str(ROOT/'yz_source/python/evaluation_runner.py'),'--request',str(transport)],
                              capture_output=True,text=True)
        self.assertEqual(result.returncode,1);self.assertIn('Planner/Monitor',result.stderr)
        self.assertEqual(json.loads((out/'accounting.json').read_text()),{'settled':True,'cost':0,'calls':0})

    def test_tampered_fixture_is_rejected_before_meter(self):
        req=request(self.directory);(Path(req['case']['fixture_dir'])/'frames/F1.png').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            runner.evaluate(req,meter_factory=lambda *args:self.fail('meter created before preflight'))

    def test_terminal_frozen_snapshot_rejects_before_model(self):
        req=request(self.directory);source=Path(req['case']['fixture_dir'])
        state=json.loads((source/'controller.json').read_bytes());state['halted']='synthetic finished'
        state['events'].append({'type':'halt','step':state['step'],'reason':state['halted']})
        (source/'controller.json').write_text(json.dumps(state))
        manifest=json.loads((source/'freeze.json').read_bytes())
        manifest['files']['controller.json']=hashlib.sha256((source/'controller.json').read_bytes()).hexdigest()
        (source/'freeze.json').write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,'terminal snapshot'):
            runner.evaluate(req,meter_factory=lambda *args:self.fail('terminal snapshot made model call'))
        self.assertEqual(json.loads((Path(req['output_dir'])/'accounting.json').read_text())['calls'],0)

    def test_frozen_same_task_handoff_reaches_monitor_context(self):
        req=request(self.directory);source=Path(req['case']['fixture_dir'])
        canonical=lambda value:json.dumps(value,sort_keys=True,separators=(',',':')).encode()
        content={'condition':'An editor prerequisite is uncertain','avoid_when':'The prerequisite was already verified',
                 'lesson':'Share the prerequisite check','roles':{'planner':'State the check','solver':'Inspect the prerequisite','monitor':'Report the observation'},
                 'signals':['editor']}
        record={'id':hashlib.sha256(canonical(content)).hexdigest(),**content}
        policy_id=hashlib.sha256(canonical([record])).hexdigest()
        req['version'].update(policy_id=policy_id,experiences=[record])
        state=json.loads((source/'controller.json').read_bytes())
        state['collaborationEvolution']={'schema_version':1,'mode':'enforce','version_id':policy_id,'experiences':[record]}
        state['collaboration']={'next_exposure':2,'next_handoff':2,'exposures':{},'actions':[],
            'handoffs':[{'experience_id':record['id'],'decision':'recheck','reason':'Prerequisite unknown','handoff':'Inspect editor prerequisite',
                         'evidence_ids':['E1'],'handoff_id':'CH1','role':'planner','frame_id':state['current'],
                         'route_id':state['planner']['active'],'version_id':policy_id,'exposure_id':'CX1'}]}
        (source/'controller.json').write_text(json.dumps(state))
        manifest=json.loads((source/'freeze.json').read_bytes())
        manifest['files']['controller.json']=hashlib.sha256((source/'controller.json').read_bytes()).hexdigest()
        (source/'freeze.json').write_text(json.dumps(manifest))
        answer=copy.deepcopy(ANSWER);answer['collaboration_review']=[{'experience_id':record['id'],'decision':'recheck',
            'reason':'Condition remains uncertain','handoff':'Check current editor','evidence_ids':['E1']}]
        captured=[];runner.evaluate(req,meter_factory=factory([json.dumps(answer)],captured))
        payload=json.loads(captured[0]['messages'][1]['content'][0]['text'])
        self.assertEqual(payload['collaboration']['incoming_handoffs'][0]['handoff_id'],'CH1')

    def test_uncertain_meter_failure_keeps_reservation(self):
        req=request(self.directory)
        def make(cfg,out):
            def sender(payload):raise RuntimeError('synthetic uncertain transport')
            return runner.make_meter(cfg,out,sender)
        with self.assertRaisesRegex(RuntimeError,'uncertain'):
            runner.evaluate(req,meter_factory=make)
        account=json.loads((Path(req['output_dir'])/'accounting.json').read_text())
        self.assertFalse(account['settled']);self.assertGreater(account['cost'],0);self.assertEqual(account['calls'],1)

    def test_live_frozen_evaluation_requires_original_request_before_meter(self):
        req=request(self.directory);req['allow_live']=True
        with self.assertRaisesRegex(ValueError,'archived original request'):
            runner.evaluate(req,meter_factory=lambda *args:self.fail('missing original made model call'))
        self.assertEqual(json.loads((Path(req['output_dir'])/'accounting.json').read_text())['calls'],0)

    def test_native_sync_and_initial_output_limit_are_preserved_exactly(self):
        req=request(self.directory);source=Path(req['case']['fixture_dir'])
        cfg=json.loads((source/'config.json').read_bytes());cfg['initial_output_tokens']=1024
        (source/'config.json').write_text(json.dumps(cfg));refresh_fixture(source)
        state=json.loads((source/'controller.json').read_bytes())
        sync={'source_sha256':hashlib.sha256((source/'frames'/(state['current']+'.png')).read_bytes()).hexdigest(),
              'reason':'stable_after_action','ocr':{'text':'editor ready'}}
        original=archive_native_monitor_request(req,sync);req['allow_live']=True;captured=[]
        runner.evaluate(req,meter_factory=factory([json.dumps(ANSWER)],captured))
        self.assertEqual(original,captured[0]);self.assertEqual(captured[0]['max_tokens'],1024)
        eq=json.loads((Path(req['output_dir'])/'request-equivalence.json').read_bytes())
        self.assertTrue(eq['matched']);self.assertEqual(eq['original_request_sha256'],eq['current_request_sha256'])

    def test_model_or_image_or_context_drift_refuses_before_meter(self):
        req=request(self.directory);source=Path(req['case']['fixture_dir'])
        original=archive_native_monitor_request(req);req['allow_live']=True
        for index,kind in enumerate(('model','image','context')):
            with self.subTest(kind=kind):
                changed=copy.deepcopy(original)
                if kind=='model':changed['model']='different-model'
                elif kind=='image':changed['messages'][1]['content'][2]['image_url']['url']='data:image/png;base64,other'
                else:
                    context=json.loads(changed['messages'][1]['content'][0]['text']);context['unexpected_evidence']='invented'
                    changed['messages'][1]['content'][0]['text']=json.dumps(context)
                (source/'payload.json').write_text(json.dumps(changed));refresh_fixture(source)
                req['output_dir']=str(self.directory/('mismatch-'+str(index)))
                with self.assertRaisesRegex(ValueError,'non-intervention input mismatch'):
                    runner.evaluate(req,meter_factory=lambda *args:self.fail('mismatched request made model call'))

    def test_equivalence_allows_actual_candidate_experience_but_preserves_other_input(self):
        req=request(self.directory);original=archive_native_monitor_request(req);req['allow_live']=True
        canonical=lambda value:json.dumps(value,sort_keys=True,separators=(',',':')).encode()
        content={'condition':'An editor prerequisite is uncertain','avoid_when':'The prerequisite was already verified',
                 'lesson':'Share the prerequisite check','roles':{'planner':'State the check','solver':'Inspect the prerequisite','monitor':'Report the observation'},
                 'signals':['editor']}
        record={'id':hashlib.sha256(canonical(content)).hexdigest(),**content}
        req['version'].update(policy_id=hashlib.sha256(canonical([record])).hexdigest(),experiences=[record])
        answer=copy.deepcopy(ANSWER);answer['collaboration_review']=[{'experience_id':record['id'],'decision':'recheck',
            'reason':'Condition remains uncertain','handoff':'Check current editor','evidence_ids':['E1']}]
        captured=[];runner.evaluate(req,meter_factory=factory([json.dumps(answer)],captured))
        actual=json.loads(captured[0]['messages'][1]['content'][0]['text'])
        self.assertEqual(actual['collaboration']['experiences'][0]['id'],record['id'])
        self.assertNotEqual(original,captured[0])
        self.assertTrue(json.loads((Path(req['output_dir'])/'request-equivalence.json').read_bytes())['matched'])

    def test_wrong_sync_screenshot_rejects_before_meter(self):
        req=request(self.directory);archive_native_monitor_request(req,{'source_sha256':'0'*64})
        req['allow_live']=True
        with self.assertRaisesRegex(ValueError,'synchronization does not match'):
            runner.evaluate(req,meter_factory=lambda *args:self.fail('wrong sync made model call'))

    def test_planner_needing_fresh_converter_stops_at_frozen_boundary(self):
        req=request(self.directory,role='planner');req['allow_live']=True
        source=Path(req['case']['fixture_dir']);(source/'payload.json').write_text('{}');refresh_fixture(source)
        with self.assertRaisesRegex(ValueError,'needs a Converter call'):
            runner.evaluate(req,meter_factory=lambda *args:self.fail('frozen boundary crossed'))

    def test_planner_diagnostic_crops_match_native_role_request(self):
        from python.suz_agent import SUZAgent
        context={'system':'Synthetic native planner instructions','payload':{'frame_id':'F2',
            'diagnosis_required':True,'evidence':{'E1':{'frame_ids':['F1','F2'],'action':{'points':[{'x':.5,'y':.5}]}}}},
            'images':[{'id':fid,'dataUrl':'data:image/png;base64,'+IMAGE} for fid in ('F1','F2')]}
        class Captured(BaseException):pass
        captured=[]
        class Client:
            def complete(self,role,payload):captured.append(copy.deepcopy(payload));raise Captured()
        class Bridge:
            def call(self,*args,**kwargs):return copy.deepcopy(context)
        agent=object.__new__(SUZAgent);agent.mode='suz';agent.config=BASE;agent.bridge=Bridge()
        agent.observation_sync=None;agent.adaptive_recovery=True;agent.failed_role_frames=set()
        agent.max_tokens=BASE['max_output_tokens'];agent.client=Client();agent.run_dir=self.directory
        agent._refresh_planner_semantics=lambda:None
        try:agent._role('planner')
        except Captured:pass
        _,generated=runner.local_request(context,BASE,'planner')
        self.assertEqual(generated,captured[0])
        self.assertEqual(len(generated['messages'][1]['content']),9)

    def test_task_requires_explicit_interaction_authorization(self):
        req=request(self.directory);req['task_level']=True;req['case']['environment']={}
        with self.assertRaisesRegex(ValueError,'authorization'):
            runner.validate_request(req)

    def test_expectation_requires_typed_values_and_no_missing_paths(self):
        expect={'checks':[{'path':'answer.x','equals':True}]}
        self.assertFalse(runner.check_expectations(expect,{'x':1},{})[0])
        self.assertFalse(runner.check_expectations(expect,{}, {})[0])

    def test_black_reset_waits_for_stable_desktop_and_captures_actual_predict_image(self):
        req,env,agent,events,observed,constructor,images=self.startup_task(['black','ready','ready','ready','ready'],'other')
        result=runner.evaluate(req,meter_factory=factory(['synthetic done']),environment_factory=env,agent_factory=agent)
        out=Path(req['output_dir']);ledger=json.loads((out/'ledger.json').read_bytes())
        self.assertEqual(result['calls'],1);self.assertGreater(result['cost'],0)
        self.assertEqual(observed,[images['other']]);self.assertEqual((out/'initial.png').read_bytes(),images['other'])
        self.assertEqual(ledger['screenshot_sha256'],hashlib.sha256(images['other']).hexdigest())
        self.assertEqual((out/'reset-raw.png').read_bytes(),images['black'])
        self.assertEqual((out/'startup-ready.png').read_bytes(),images['ready'])
        ready=json.loads((out/'startup-readiness.json').read_bytes());self.assertTrue(ready['ready'])
        self.assertGreaterEqual(ready['samples'][-1]['stable_frames'],3)
        self.assertGreaterEqual(ready['samples'][-1]['elapsed_seconds'],8)
        self.assertNotIn('startup_readiness',constructor[0])
        self.assertLess(events.index('seal'),events.index('official_grade'))
        self.assertLess(events.index('official_grade'),events.index('agent_close'))
        self.assertEqual(events[-1],'env_close')
        self.assertEqual(events.count('sentinel'),1)

    def test_black_desktop_timeout_has_zero_model_calls_and_preserves_cleanup(self):
        req,env,agent,events,observed,_,_=self.startup_task(['black'])
        with self.assertRaisesRegex(RuntimeError,'nonblack stable frame'):
            runner.evaluate(req,meter_factory=factory([]),environment_factory=env,agent_factory=agent)
        out=Path(req['output_dir'])
        self.assertEqual(json.loads((out/'accounting.json').read_bytes()),{'settled':True,'cost':0,'calls':0})
        self.assertFalse(json.loads((out/'startup-readiness.json').read_bytes())['ready'])
        self.assertEqual(observed,[]);self.assertNotIn('predict',events);self.assertNotIn('sentinel',events)
        self.assertIn('seal',events);self.assertIn('agent_close',events);self.assertEqual(events[-1],'env_close')

    def test_refreshed_black_initial_frame_stops_before_native_predict(self):
        req,env,agent,events,observed,_,_=self.startup_task(['ready'],'black')
        with self.assertRaisesRegex(RuntimeError,'initial observation is black'):
            runner.evaluate(req,meter_factory=factory([]),environment_factory=env,agent_factory=agent)
        self.assertEqual(observed,[]);self.assertNotIn('predict',events);self.assertNotIn('sentinel',events)
        self.assertEqual(json.loads((Path(req['output_dir'])/'accounting.json').read_bytes())['calls'],0)

    def test_startup_readiness_rejects_unknown_or_unbounded_settings(self):
        for settings in ({'enabled':False},{'timeout_seconds':900},{'interval_seconds':0},
                         {'stable_frames':True},{'stable_frames':1},{'timeout_seconds':1}):
            with self.subTest(settings=settings),self.assertRaisesRegex(ValueError,'startup_readiness'):
                runner.readiness_policy(settings)

    def test_task_grade_uses_official_result_and_keeps_pair_inputs_equal(self):
        req=request(self.directory);req['task_level']=True
        task_file=self.directory/'task.json';task_file.write_text(json.dumps({'id':'evaluation-unit-task','instruction':'Inspect editor'}))
        config_file=self.directory/'task-config.json';config_file.write_text(json.dumps(BASE))
        req['case']={'case_id':'heldout-task','task_id':'evaluation-unit-task','task_file':str(task_file),
                     'config_file':str(config_file),'environment':{'provider_name':'docker','path_to_vm':'synthetic-only'},
                     'interaction_authorized':True}
        class Environment:
            def __init__(self,**kwargs):self.closed=False
            def reset(self,**kwargs):return {'screenshot':base64.b64decode(IMAGE)}
            def step(self,*args,**kwargs):return {'screenshot':base64.b64decode(IMAGE)},0,True,{}
            def evaluate(self):return 0
            def close(self):self.closed=True
        class Gate:
            enabled=True
            def __init__(self,*args):pass
            def observe(self,env,obs,**kwargs):return obs
        class Agent:
            max_steps=1
            def __init__(self,cfg,directory,client,node):
                self.client,self.config=client,cfg
                if cfg.get('collaboration_learning'):raise AssertionError('evaluation enabled learning')
            def predict(self,*args,**kwargs):
                self.client.complete('solver',{'model':'synthetic-solver','messages':[],'max_tokens':100})
                return '',['DONE'],{'suz_status':'visually_accepted'}
            def finish_task(self,reason):pass
            def close(self):pass
        for adapter in ('osworld','miniwob'):
            hashes=[];req['case']['adapter']=adapter
            req['case']['environment']=({'task_name':'search-engine','seed':12} if adapter=='miniwob'
                else {'provider_name':'docker','path_to_vm':'synthetic-only'})
            for arm in ('baseline','candidate'):
                req['arm']=arm;req['output_dir']=str(self.directory/(adapter+'-'+arm))
                with patch('python.run_osworld.ObservationGate',Gate),patch('python.run_osworld.guarded_evaluate',side_effect=lambda env,seconds:env.evaluate()):
                    runner.evaluate(req,meter_factory=factory(['synthetic done']),environment_factory=Environment,agent_factory=Agent)
                out=Path(req['output_dir']);gate=json.loads((out/'gate.json').read_text());ledger=json.loads((out/'ledger.json').read_text())
                self.assertFalse(gate['accepted']);self.assertEqual(gate['quality_score'],0)
                self.assertEqual(gate['producer'],'production_task_gate');self.assertEqual(ledger['provenance'],'synthetic')
                hashes.append([ledger[k] for k in ('input_sha256','config_sha256','screenshot_sha256')])
            self.assertEqual(hashes[0],hashes[1])

if __name__=='__main__':unittest.main(verbosity=2)
