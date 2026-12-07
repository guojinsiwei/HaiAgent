"""One evaluation arm: native frozen role or an explicitly authorized OSWorld task.

The worker owns scheduling and publication. This adapter owns actual calls, native
gates, independent expected-result checks, immutable evidence and complete cost.
"""
from __future__ import annotations
import argparse
import base64
import copy
import hashlib
import io
import json
import math
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'yz_source'))

def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')

def digest(value):
    return hashlib.sha256(value).hexdigest()

def write_json(path, value):
    path.write_bytes(encoded(value))

def finite_positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0

def resolved(base, value):
    if not isinstance(value, str) or not value:
        raise ValueError('file path required')
    return (base / value).resolve()

def validate_request(request):
    required = {'schema_version','case','task_level','arm','version','runtime_sha256',
                'output_dir','budget_cny','allow_live','node','base_dir'}
    extras={'main_coverage','parent_version'} if isinstance(request,dict) and 'main_coverage' in request else set()
    if not isinstance(request, dict) or set(request) != required|extras or request['schema_version'] != 1:
        raise ValueError('invalid evaluation request')
    if (type(request['task_level']) is not bool or type(request['allow_live']) is not bool
            or request['arm'] not in ('baseline', 'candidate') or not finite_positive(request['budget_cny'])
            or not Path(request['output_dir']).is_absolute() or not Path(request['base_dir']).is_absolute()):
        raise ValueError('invalid evaluation bounds')
    case = request['case']
    if not isinstance(case, dict) or not all(isinstance(case.get(k), str) and case[k] for k in ('case_id','task_id')):
        raise ValueError('case identity required')
    version = request['version']
    if not isinstance(version, dict) or not all(k in version for k in ('id','policy_id','experiences')):
        raise ValueError('pinned version required')
    scope=case.get('intervention_scope','collaboration')
    if scope not in ('collaboration','execution_policy','workflow','main_workflow'):
        raise ValueError('unknown intervention scope')
    expected_scope='main_workflow' if (version.get('workflow') or {}).get('hook')=='agent_main' else 'workflow'
    if version.get('workflow') is not None and scope!=expected_scope:
        raise ValueError('workflow evaluation requires explicit intervention_scope')
    if version.get('execution_policy') is not None and scope not in ('execution_policy','workflow','main_workflow'):
        raise ValueError('execution-policy evaluation requires explicit intervention_scope')
    if request['task_level']:
        if case.get('interaction_authorized') is not True:
            raise ValueError('task-level GUI interaction requires explicit authorization')
        if not isinstance(case.get('environment'), dict):
            raise ValueError('OSWorld environment required')
        if case.get('adapter', 'osworld') not in ('osworld','miniwob'):
            raise ValueError('unsupported task adapter')
        if case.get('adapter')=='miniwob':
            validate_miniwob_environment(case['environment'])
        if 'startup_readiness' in case['environment']:
            readiness_policy(case['environment']['startup_readiness'])
    else:
        if scope=='main_workflow':
            if case.get('role')!='main_workflow' or case.get('stage') is not None:
                raise ValueError('main workflow requires the frozen observation-entry boundary')
        elif case.get('role') not in ('planner','monitor') or case.get('stage') is not None:
            raise ValueError('only frozen non-contract Planner/Monitor steps are supported')
        if case.get('kind') not in ('normal','failure'):
            raise ValueError('normal/failure local case required')
        checks = case.get('expect', {}).get('checks')
        if not isinstance(checks, list) or not checks:
            raise ValueError('predeclared independent expected-result checks required')
        for row in checks:
            if not isinstance(row, dict) or set(row) != {'path','equals'} or not isinstance(row['path'], str):
                raise ValueError('invalid expected-result check')
            if not (row['path'].startswith('answer.') or row['path'].startswith('state.')):
                raise ValueError('expected check must address answer or controller state')
    return request

def check_expectations(expectation, answer, state):
    data = {'answer': answer, 'state': state}
    results = []
    for check in expectation['checks']:
        value = data
        try:
            for part in check['path'].split('.'):
                value = value[int(part)] if isinstance(value, list) else value[part]
            match = type(value) is type(check['equals']) and value == check['equals']
        except (KeyError, ValueError, IndexError, TypeError):
            match = False
        results.append({'path': check['path'], 'matched': match})
    return all(row['matched'] for row in results), results

def copy_frozen_fixture(source, destination):
    manifest_bytes = (source / 'freeze.json').read_bytes()
    manifest = json.loads(manifest_bytes)
    files = manifest.get('files')
    if not isinstance(files, dict) or not {'controller.json','config.json'} <= set(files):
        raise ValueError('frozen controller/config manifest required')
    destination.mkdir()
    for name, expected in files.items():
        src = (source / name).resolve()
        if not src.is_relative_to(source) or not isinstance(expected, str):
            raise ValueError('fixture path outside source')
        data = src.read_bytes()
        if digest(data) != expected:
            raise ValueError('frozen input hash mismatch: ' + name)
        dst = destination / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    (destination / 'freeze.json').write_bytes(manifest_bytes)
    state = json.loads((destination / 'controller.json').read_bytes())
    for frame in state.get('frames', []) + state.get('transientFrames', []):
        if 'frames/' + frame['id'] + '.png' not in files:
            raise ValueError('screenshot missing from frozen manifest')
    return manifest

def prepare_config(base, request):
    cfg = copy.deepcopy(base)
    for key in ('context_evolution','harness_evolution','collaboration_registry','collaboration_learning',
                'collaboration_evolution','collaboration_source_sha256'):
        cfg.pop(key, None)
    if not cfg.get('structured_context') or not cfg.get('adaptive_recovery'):
        raise ValueError('evaluation requires structured context and adaptive recovery')
    nonintervention = copy.deepcopy(cfg)
    # Budget allowance is an execution bound, not a model input. Keep inherited
    # shared budgets and endpoint safety, while adding the worker's arm cap.
    cfg.update(allow_live=request['allow_live'], monetary_limits_disabled=False,
               budget_cny=request['budget_cny'], task_id=request['case']['task_id'])
    cfg['collaboration_evolution'] = {'schema_version':1,'mode':'enforce',
        'version_id':request['version']['policy_id'],'experiences':request['version']['experiences']}
    if 'execution_policy' in request['version']:
        cfg['collaboration_evolution']['execution_policy']=copy.deepcopy(request['version']['execution_policy'])
    if 'workflow' in request['version']:
        cfg['collaboration_evolution']['workflow']=copy.deepcopy(request['version']['workflow'])
    cfg['collaboration_source_sha256'] = request['runtime_sha256']
    return cfg, digest(encoded(nonintervention))

class FrozenBridge:
    def __init__(self, request, fixture):
        config=json.loads((fixture/'config.json').read_bytes())
        self.structured_operations=bool(config.get('route_execution') or config.get('hld_controls'))
        self.process = subprocess.Popen([request['node'], str(ROOT/'yz_source/src/evaluation-rpc.mjs')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8', bufsize=1)
        self.messages = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True); self.reader.start()
        self.errors = threading.Thread(target=self._drain_errors, daemon=True); self.errors.start()
        try:
            result = self.call('init', fixture_dir=str(fixture), version=request['version'], runtime_sha256=request['runtime_sha256'],
                               intervention_scope=request['case'].get('intervention_scope','collaboration'))
            if result['task_id'] != request['case']['task_id']:
                raise ValueError('case task_id differs from frozen task identity')
            self.intervention_system_suffix = result['intervention_system_suffix']
        except BaseException:
            self.close(); raise
    def _read(self):
        for line in self.process.stdout:
            self.messages.put(line)
        self.messages.put(None)
    def _drain_errors(self):
        for _line in self.process.stderr:
            pass
    def call(self, op, **kwargs):
        if op=='propose' and 'value' in kwargs:
            from .runtime import native_proposal
            kwargs['value']=native_proposal(kwargs['value'],self.structured_operations)
        self.process.stdin.write(json.dumps({'op':op,**kwargs})+'\n'); self.process.stdin.flush()
        line = self.messages.get(timeout=45)
        if line is None:
            raise RuntimeError('evaluation controller exited')
        reply = json.loads(line)
        if not reply['ok']:
            raise ValueError(reply['error'])
        return reply['result']
    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            try: self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill(); self.process.wait(timeout=5)
        self.reader.join(timeout=2);self.errors.join(timeout=2)
        self.process.stdout.close();self.process.stderr.close()

def make_meter(cfg, directory, sender=None):
    from python.runtime import MeteredClient
    class RecordedMeter(MeteredClient):
        def _complete_once(self, role, payload, *args, **kwargs):
            with (directory/'requests.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps({'role':role,'payload':payload},ensure_ascii=False)+'\n')
            return super()._complete_once(role,payload,*args,**kwargs)
    return RecordedMeter(cfg, directory, sender=sender)


def local_request(context, cfg, role, observation_sync=None):
    """Native role inputs, including synchronized observation and diagnostic views."""
    context = copy.deepcopy(context)
    if observation_sync:
        from python.ui_interruptions import INTERRUPTION_POLICY
        context['payload']['observation_sync'] = copy.deepcopy(observation_sync)
        context['system'] += '\n' + INTERRUPTION_POLICY
    content = [{'type':'text','text':json.dumps(context['payload'],ensure_ascii=False)}]
    for image in context['images']:
        content.extend([{'type':'text','text':'Screenshot '+image['id']},
                        {'type':'image_url','image_url':{'url':image['dataUrl']}}])
    if role == 'planner' and context['payload'].get('diagnosis_required',False) and cfg.get('diagnostic_crops',True):
        from python.visual import diagnostic_crops
        for view in diagnostic_crops(context['images'],context['payload']['evidence']):
            content.extend([{'type':'text','text':json.dumps(view['metadata'])},
                            {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(view['bytes']).decode()}}])
    payload = {'model':cfg['role_model'],'temperature':0,
               'max_tokens':cfg.get('role_max_tokens',cfg.get('initial_output_tokens',cfg['max_output_tokens'])),
               'messages':[{'role':'system','content':context['system']},{'role':'user','content':content}]}
    if cfg.get('adaptive_recovery') and cfg.get('role_reasoning_effort'):
        payload['reasoning_effort'] = cfg['role_reasoning_effort']
    return context, payload


def check_policy_request_equivalence(original, current, native, intervention_suffix, sources, role):
    """Validate native history first, then bounded whole-record policy transformations.

    Frozen local support currently ends at Planner/Monitor. Solver-specific budget
    projections are deliberately not allowlisted by this verifier.
    """
    if role not in ('planner','monitor'):
        raise ValueError('unsupported policy local role')
    def normalize(value):
        value=copy.deepcopy(value)
        block=value['messages'][1]['content'][0]
        block['text']=json.dumps(json.loads(block['text']),sort_keys=True,ensure_ascii=False,separators=(',',':'))
        return value
    if normalize(original)!=normalize(native):
        raise ValueError('frozen archived policy request mismatch')
    reference=check_request_equivalence(original,native,intervention_suffix)
    before=json.loads(native['messages'][1]['content'][0]['text'])
    rewritten=copy.deepcopy(current)
    after=json.loads(rewritten['messages'][1]['content'][0]['text'])
    def key(value):return encoded(value)
    if role=='planner':
        a,b=before.get('memory',[]),after.get('memory',[])
        if not isinstance(a,list) or not isinstance(b,list):raise ValueError('invalid policy memories')
        pool={m['id']:m for m in sources['memory']}
        ids=[m.get('id') for m in b]
        if len(set(ids))!=len(ids) or any(pool.get(m.get('id'))!=m for m in b):
            raise ValueError('policy changed memory contents or duplicated records')
        ba,bb=before.get('memory_budget',{}),after.get('memory_budget',{})
        required={'reserved_chars','used_chars','omitted_ids','whole_records'}
        if set(ba)!=required or set(bb)!=required:
            raise ValueError('invalid policy memory budget')
        universe=[m['id'] for m in a]+ba['omitted_ids']
        current_ids=ids+bb['omitted_ids']
        if sorted(universe)!=sorted(current_ids) or len(set(current_ids))!=len(current_ids):
            raise ValueError('policy expanded or lost recalled memory records')
        size=len(json.dumps(b,ensure_ascii=False,separators=(',',':')).encode('utf-16-le'))//2
        if (bb['reserved_chars']!=ba['reserved_chars'] or bb['whole_records'] is not True
                or bb['used_chars']!=size or size>bb['reserved_chars']):
            raise ValueError('policy changed memory budget constraints')
        sa,sb=before.get('structured_context'),after.get('structured_context')
        if not isinstance(sa,dict) or not isinstance(sb,dict) or set(sa)!=set(sb):
            raise ValueError('invalid policy structured context')
        fields={'facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'}
        for name in sa:
            if name in fields:
                if not isinstance(sb[name],list) or sorted(map(key,sa[name]))!=sorted(map(key,sb[name])):
                    raise ValueError('policy changed structured record contents')
            elif sa[name]!=sb[name]:raise ValueError('policy changed structured metadata')
        ea,eb=before.get('evidence',{}),after.get('evidence',{})
        allowed=set(ea)|{eid for row in b for eid in row.get('evidence_ids',[])}
        if (not set(ea)<=set(eb) or not set(eb)<=allowed or
                any(sources['evidence'].get(eid)!=row for eid,row in eb.items())):
            raise ValueError('policy changed evidence contents or unrelated evidence')
        # Restore only independently verified fields before the strict comparison.
        for name in ('memory','memory_budget','structured_context','evidence'):
            if name in before:after[name]=copy.deepcopy(before[name])
    rewritten['messages'][1]['content'][0]['text']=json.dumps(after,ensure_ascii=False)
    check_request_equivalence(native,rewritten,intervention_suffix)
    return {**reference,'current_request_sha256':digest(encoded(current)),
            'native_reference_sha256':digest(encoded(native)),'intervention_scope':'execution_policy',
            'whole_record_sources_verified':True,
            'allowed_changes':reference['allowed_changes']+(['memory selection/order within original recall set',
              'structured record order','original evidence for selected memories'] if role=='planner' else [])}


def check_request_equivalence(original, current, intervention_suffix):
    """Only runtime collaboration guidance and its exact native rules may vary."""
    def project(value):
        value = copy.deepcopy(value)
        messages = value.get('messages')
        if (not isinstance(messages,list) or len(messages)!=2 or messages[0].get('role')!='system'
                or messages[1].get('role')!='user' or not isinstance(messages[0].get('content'),str)
                or not isinstance(messages[1].get('content'),list) or not messages[1]['content']
                or messages[1]['content'][0].get('type')!='text'):
            raise ValueError('unsupported frozen original request shape')
        block = messages[1]['content'][0]
        data = json.loads(block['text'])
        if not isinstance(data,dict):
            raise ValueError('frozen role context must be an object')
        if 'collaboration' in data:
            del data['collaboration']
            if messages[0]['content'].count(intervention_suffix)!=1:
                raise ValueError('collaboration guidance lacks exact native system rules')
            messages[0]['content'] = messages[0]['content'].replace(intervention_suffix,'',1)
        # Preserve all content/model/image fields; only normalize JSON whitespace/key order.
        block['text'] = json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':'))
        return value
    before, after = project(original), project(current)
    if before != after:
        raise ValueError('frozen request non-intervention input mismatch')
    return {'matched':True,'original_request_sha256':digest(encoded(original)),
            'current_request_sha256':digest(encoded(current)),
            'nonintervention_sha256':digest(encoded(before)),
            'allowed_changes':['context.collaboration','native collaboration system rules']}


def frozen_original_request(fixture, manifest, live):
    names = [name for name in ('original-request.json','payload.json') if name in manifest['files']]
    if not names:
        if live:
            raise ValueError('live frozen evaluation requires an archived original request')
        return None
    originals = [json.loads((fixture/name).read_bytes()) for name in names]
    if any(item!=originals[0] for item in originals[1:]):
        raise ValueError('conflicting frozen original requests')
    return originals[0]

def prepare_local_input(request, output):
    """Build and verify frozen role inputs without creating a model client.

    The caller owns the returned bridge and must close it. Failures close the
    bridge here. Both coverage preflight and paid evaluation share this boundary.
    """
    case=request['case']; fixture=output/'input-source'
    manifest=copy_frozen_fixture(resolved(Path(request['base_dir']),case['fixture_dir']),fixture)
    cfg, config_hash=prepare_config(json.loads((fixture/'config.json').read_bytes()),request)
    state=json.loads((fixture/'controller.json').read_bytes())
    if state['taskId'] != case['task_id']:
        raise ValueError('case task identity mismatch')
    input_value={'schema_version':1,'task_id':case['task_id'],'role':case['role'],'stage':None,
                 'freeze_files':manifest['files'],'expect':case['expect'],
                 'intervention':'experience_version_at_current_role; frozen_same_task_handoffs_retained'}
    if case.get('intervention_scope') in ('execution_policy','workflow'):
        input_value['intervention_scope']=case['intervention_scope']
        input_value['intervention']='versioned executable memory/information/handoff policy' if case['intervention_scope']=='execution_policy' else 'native role followed by before_solver workflow; stop before Solver/GUI'
    write_json(output/'input.json',input_value)
    screenshot_hash=digest(encoded({k:v for k,v in manifest['files'].items() if k.startswith('frames/')}))
    with_context=FrozenBridge(request,fixture)
    try:
        original=frozen_original_request(fixture,manifest,request['allow_live'])
        saved_agent=json.loads((fixture/'agent-state.json').read_bytes()) if 'agent-state.json' in manifest['files'] else {}
        observation_sync=saved_agent.get('observation_sync')
        if observation_sync:
            current_image=fixture/'frames'/(state['current']+'.png')
            if observation_sync.get('source_sha256')!=digest(current_image.read_bytes()):
                raise ValueError('frozen observation synchronization does not match current screenshot')
        if original is not None and case['role']=='planner':
            trace=state.get('semanticTrace',{})
            pending=[row for row in state['transitions'] if int(row['id'][1:])>trace.get('lastEvidenceNumber',0)]
            fresh=(trace.get('current') or {}).get('frame_id')==state['current']
            failed_here=(state.get('lastConverterAttemptFrame')==state['current'] and
                         state.get('activeRoleErrors',{}).get('converter'))
            if state['current'] and not (fresh and not pending) and not failed_here:
                raise ValueError('frozen Planner needs a Converter call; capture the post-refresh role boundary')
        context,payload=local_request(with_context.call('context',role=case['role']),cfg,case['role'],observation_sync)
        write_json(output/'context.json',context)
        if original is not None:
            if case.get('intervention_scope') in ('execution_policy','workflow'):
                native_context,native=local_request(with_context.call('context_native',role=case['role']),cfg,case['role'],observation_sync)
                sources=with_context.call('policy_sources')
                equivalent=check_policy_request_equivalence(original,payload,native,with_context.intervention_system_suffix,sources,case['role'])
                write_json(output/'native-reference-context.json',native_context)
                write_json(output/'native-reference-request.json',native)
                write_json(output/'policy-source-records.json',sources)
            else:
                equivalent=check_request_equivalence(original,payload,with_context.intervention_system_suffix)
            write_json(output/'request-equivalence.json',equivalent)
        else:
            write_json(output/'request-equivalence.json',{'matched':False,'reason':'synthetic test without archived request'})
        write_json(output/'initial-payload.json',payload)
        return {'case':case,'cfg':cfg,'config_hash':config_hash,'screenshot_hash':screenshot_hash,
                'bridge':with_context,'context':context,'payload':payload,'observation_sync':observation_sync,'fixture':fixture,
                'manifest':manifest}
    except BaseException:
        with_context.close()
        raise


def run_local(request, output, meter_factory=make_meter):
    prepared=prepare_local_input(request,output)
    case,cfg,config_hash,screenshot_hash=(prepared[k] for k in ('case','cfg','config_hash','screenshot_hash'))
    with_context,context,payload=(prepared[k] for k in ('bridge','context','payload'))
    meter=None
    try:
        meter=meter_factory(cfg,output)
        if case.get('intervention_scope')=='workflow':
            return run_frozen_workflow(prepared,output,meter)
        from python.runtime import parse_json
        from python.recovery import normalize_role_value
        from python.suz_agent import repair_feedback
        errors=[]; accepted=False; answer=None
        for attempt in range(2):
            raw=meter.complete(case['role'],payload)
            with (output/'role-outputs.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps({'attempt':attempt,'output':raw},ensure_ascii=False)+'\n')
            try:
                answer=normalize_role_value(case['role'],None,parse_json(raw),context)
                with_context.call('apply',role=case['role'],value=answer)
                accepted=True; break
            except (ValueError,TypeError,KeyError) as error:
                errors.append(str(error))
                if attempt==0:
                    payload['messages'].extend([{'role':'assistant','content':raw},
                        {'role':'user','content':repair_feedback(case['role'],None,context,raw,error)}])
        final=with_context.call('snapshot');write_json(output/'final-controller.json',final)
        matched,checks=check_expectations(case['expect'],answer,final)
        write_json(output/'local-result.json',{'accepted':accepted,'expectations_matched':matched,
            'checks':checks,'protocol_errors':errors,'gui_actions':0,'task_success':None})
        return {'meter':meter,'accepted':accepted,'false_accept':accepted and not matched,
                'quality_score':int(accepted and matched),'config_sha256':config_hash,
                'screenshot_sha256':screenshot_hash,'model':cfg['role_model']}
    except BaseException as error:
        if meter is not None: error.evaluation_meter=meter
        raise
    finally:
        with_context.close()

def run_frozen_workflow(prepared, output, meter, prefix_only=False):
    """Use the actual Agent role runner and graph host, stopping before Solver.

    The native role refresh/repair, model accounting and controller gates are
    shared with production. No action executor or observe operation is exposed.
    """
    from python.suz_agent import SUZAgent
    from python.workflow_execution import execute_workflow
    from python.runtime import RunStop
    case,cfg=prepared['case'],prepared['cfg']
    bridge=prepared['bridge'];answers={}
    class CapturingBridge:
        def call(self, op, **kwargs):
            value=bridge.call(op,**kwargs)
            if op=='apply':answers[kwargs['role']]=copy.deepcopy(kwargs['value'])
            return value
    class InputCheckedMeter:
        def __init__(self):self.first=True
        def complete(self, role, payload):
            if self.first:
                if role!=case['role'] or payload!=prepared['payload']:
                    raise RunStop('native workflow entry differs from verified frozen role input')
                self.first=False
            return meter.complete(role,payload)
    agent=object.__new__(SUZAgent)
    agent.mode='suz';agent.config=cfg;agent.bridge=CapturingBridge();agent.client=InputCheckedMeter()
    agent.observation_sync=prepared['observation_sync'];agent.adaptive_recovery=True
    agent.failed_role_frames=set();agent.external_critic=None;agent.goal_policy_v061=False
    agent.max_tokens=cfg.get('initial_output_tokens',cfg['max_output_tokens']);agent.run_dir=output
    initial_ok=agent._role(case['role'])
    # Production calls Monitor before the final schedule check. Finish that
    # same required Planner/semantic-refresh path before entering the hook.
    if case['role']=='monitor' and bridge.call('schedule').get('plan'):
        agent._role('planner')
    if prefix_only:
        start=bridge.call('workflow_start',value={'hook':'before_solver'})
        step=start
        if start.get('status')=='ready':
            step=bridge.call('workflow_next',value={k:start[k] for k in ('run_id','frame_id')})
        if step.get('outcome')=='aborted':
            raise RunStop('workflow prefix aborted: '+str(step.get('reason')))
        state=bridge.call('snapshot').get('workflowExecution') or {}
        return {'next_operation':step.get('operation'),'retrieved_evidence':state.get('supplemental') or {}}
    event_start=len(bridge.call('snapshot').get('events',[]))
    workflow=execute_workflow(agent)
    final=bridge.call('snapshot');write_json(output/'final-controller.json',final)
    wf_state=final.get('workflowExecution') or {}
    operations=[]
    for event in final.get('events',[])[event_start:]:
        if event.get('type')=='workflow_role_completed' and not event.get('skipped'):
            operations.append({'role':event['role']})
        elif event.get('type')=='workflow_evidence_retrieved' and event.get('evidence_ids'):
            operations.append({'retrieve':event['evidence_ids'],'for_role':event['role']})
    # Acceptance requires the target native role to have succeeded, including
    # a bounded graph retry, and no unresolved error for that same role.
    accepted=case['role'] in answers and not final.get('activeRoleErrors',{}).get(case['role'])
    answer=answers.get(case['role'])
    matched,checks=check_expectations(case['expect'],answer,final)
    summary={'producer':'native_workflow_execution','boundary':'before_solver','stopped_before_gui':True,
             'completed':workflow.get('status')=='disabled' or
                 (workflow.get('status')=='done' and workflow.get('outcome')=='completed' and
                  wf_state.get('status')=='done' and wf_state.get('outcome')=='completed'),
             'operations':operations}
    write_json(output/'workflow-result.json',{'host':workflow,'execution':wf_state,'summary':summary,'initial_role_accepted':initial_ok})
    write_json(output/'local-result.json',{'accepted':accepted,'expectations_matched':matched,'checks':checks,
        'gui_actions':0,'task_success':None,'workflow':summary})
    return {'meter':meter,'accepted':accepted,'false_accept':accepted and not matched,
            'quality_score':int(accepted and matched),'config_sha256':prepared['config_hash'],
            'screenshot_sha256':prepared['screenshot_hash'],'model':cfg['role_model'],'workflow':summary}


def readiness_policy(value):
    defaults={'timeout_seconds':90,'interval_seconds':2,'stable_frames':3}
    if not isinstance(value,dict) or set(value)-set(defaults):
        raise ValueError('invalid startup_readiness fields')
    policy={**defaults,**value}
    timeout,interval,stable=(policy[key] for key in defaults)
    if (not finite_positive(timeout) or not 8<=timeout<=300
            or not finite_positive(interval) or not .05<=interval<=5
            or type(stable) is not int or not 2<=stable<=10
            or timeout<interval*(stable-1)):
        raise ValueError('invalid startup_readiness bounds')
    return policy


def desktop_frame_stats(raw):
    """Ubuntu desktop startup guard; this checks visible content, not task readiness."""
    if not isinstance(raw,bytes):
        raise ValueError('startup screenshot bytes required')
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as image:
        image.load();preview=image.convert('RGB').resize((160,90))
    pixels=list(preview.getdata())
    black_fraction=sum(max(pixel)<16 for pixel in pixels)/len(pixels)
    colors=len(set(pixels))
    return {'nonblack':black_fraction<.95 and colors>64,'black_fraction':black_fraction,'colors':colors}


def await_desktop_frame(env, policy, output):
    reader=getattr(getattr(env,'controller',None),'get_screenshot',None) or getattr(env,'get_screenshot',None)
    if not callable(reader):
        raise ValueError('startup readiness requires read-only get_screenshot')
    started=time.monotonic();deadline=started+policy['timeout_seconds'];samples=[]
    previous=None;stable=0
    while time.monotonic()<deadline:
        now=time.monotonic();row={'elapsed_seconds':round(now-started,4)}
        try:
            raw=reader();stats=desktop_frame_stats(raw);identity=digest(raw)
            stable=stable+1 if stats['nonblack'] and identity==previous else int(stats['nonblack'])
            previous=identity if stats['nonblack'] else None
            row.update(stats,sha256=identity,stable_frames=stable)
        except Exception as error:
            stable=0;previous=None;row.update(error_type=type(error).__name__,stable_frames=0)
        samples.append(row)
        elapsed=time.monotonic()-started
        if stable>=policy['stable_frames'] and elapsed>=8 and time.monotonic()<deadline:
            (output/'startup-ready.png').write_bytes(raw)
            write_json(output/'startup-readiness.json',{'ready':True,'policy':policy,'minimum_observation_seconds':8,
                'criterion':'Ubuntu desktop nonblack/color content and stable complete PNG bytes; no task-success claim',
                'samples':samples,'ready_sha256':identity})
            return raw
        remaining=deadline-time.monotonic()
        if remaining>0:time.sleep(min(policy['interval_seconds'],remaining))
    write_json(output/'startup-readiness.json',{'ready':False,'policy':policy,'minimum_observation_seconds':8,'samples':samples})
    raise TimeoutError('desktop startup did not reach a nonblack stable frame before deadline')


def validate_miniwob_environment(environment):
    import re
    if (set(environment)!={'task_name','seed'} or
            not isinstance(environment['task_name'],str) or
            not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',environment['task_name']) or
            type(environment['seed']) is not int or environment['seed']<0):
        raise ValueError('MiniWoB requires a task name and nonnegative integer seed')


def run_task_case(request, output, meter_factory=make_meter, environment_factory=None, agent_factory=None):
    case=request['case'];base=Path(request['base_dir'])
    task_bytes=resolved(base,case['task_file']).read_bytes();config_bytes=resolved(base,case['config_file']).read_bytes()
    task=json.loads(task_bytes)
    if task.get('id')!=case['task_id']:
        raise ValueError('task file identity mismatch')
    cfg,config_hash=prepare_config(json.loads(config_bytes),request)
    write_json(output/'input.json',{'schema_version':1,'task':task,'config_sha256':digest(config_bytes),
                                  'environment':case['environment'],
                                  **({'intervention_scope':case['intervention_scope']} if case.get('intervention_scope') in ('execution_policy','workflow','main_workflow') else {})})
    (output/'task-source.json').write_bytes(task_bytes)
    (output/'config-source.json').write_bytes(config_bytes)
    # Environment settings belong to the predeclared suite, not model-generated text.
    environment=copy.deepcopy(case['environment'])
    miniwob=case.get('adapter')=='miniwob'
    require_readiness=not miniwob and (environment_factory is None or 'startup_readiness' in environment)
    startup_policy=readiness_policy(environment.pop('startup_readiness',{}))
    if miniwob:
        validate_miniwob_environment(environment)
        if environment_factory is None:
            from python.miniwob_adapter import MiniwobEnvironment
            environment_factory=MiniwobEnvironment
    else:
        for key in ('provider_name','path_to_vm'):
            if not isinstance(environment.get(key),str) or not environment[key]:
                raise ValueError('task environment needs '+key)
        environment.update(action_space='pyautogui',require_a11y_tree=False,require_terminal=False)
        if environment_factory is None:
            from desktop_env.desktop_env import DesktopEnv
            from python.osworld_environment import OfficialDesktopAdapter
            environment_factory=lambda **kw: OfficialDesktopAdapter(DesktopEnv(**kw))
    if agent_factory is None:
        from python.suz_agent import SUZAgent
        agent_factory=SUZAgent
    from python.run_osworld import run_task
    meter=meter_factory(cfg,output);env=None;agent=None;initial=[]
    class InitialCapture:
        def __init__(self, wrapped): self.wrapped=wrapped
        def __getattr__(self,name): return getattr(self.wrapped,name)
        def reset(self, **kwargs):
            result=self.wrapped.reset(**kwargs)
            data=result.get('screenshot')
            if not isinstance(data,bytes): raise ValueError('initial screenshot bytes required')
            (output/'reset-raw.png').write_bytes(data)
            if require_readiness:
                result={**result,'screenshot':await_desktop_frame(self.wrapped,startup_policy,output)}
            return result
    try:
        agent=agent_factory(cfg,output,client=meter,node=request['node'])
        native_predict=agent.predict
        def capture_predict(instruction, observation, *args, **kwargs):
            if not initial:
                # ObservationGate may refresh reset's image. Bind the ledger to the
                # actual observation entering the native Agent, without replacing it.
                data=observation.get('screenshot')
                if not isinstance(data,bytes):raise ValueError('model initial screenshot bytes required')
                if require_readiness and not desktop_frame_stats(data)['nonblack']:
                    raise ValueError('model initial observation is black after desktop readiness')
                initial.append(digest(data));(output/'initial.png').write_bytes(data)
            return native_predict(instruction,observation,*args,**kwargs)
        agent.predict=capture_predict
        env=environment_factory(**environment)
        result=run_task(agent,InitialCapture(env),task,output)
        if result.get('error') or result.get('grading_error') or result.get('official_score') is None:
            raise RuntimeError('task evaluation did not produce a complete official grade: '+str(result.get('error') or result.get('grading_error')))
        # Official score, not internal DONE or Critic agreement, is the outcome.
        accepted=type(result['official_score']) in (int,float) and result['official_score']==1
        if not initial: raise ValueError('task initial screenshot missing')
        return {'meter':meter,'accepted':accepted,'false_accept':False,'quality_score':int(accepted),
                'config_sha256':config_hash,'screenshot_sha256':initial[0],
                'model':json.dumps({'role':cfg['role_model'],'solver':cfg['solver_model']},sort_keys=True)}
    except BaseException as error:
        error.evaluation_meter=meter
        raise
    finally:
        if agent is not None: agent.close()
        if env is not None: env.close()

def accounting(meter):
    if meter is None: return {'settled':True,'cost':0,'calls':0}
    return {'settled':all(r['status'] in ('settled','not_sent') for r in meter.calls.values()),
            'cost':meter.spent,'calls':len(meter.calls)}

def descriptor(output, name):
    return {'path':name,'sha256':digest((output/name).read_bytes())}

def write_bundle(request, output, result):
    meter=result['meter'];acct=accounting(meter)
    if not acct['settled'] or acct['calls']<1:
        raise ValueError('complete settled model calls required')
    # All attempts, including protocol/transport repair, enter the archives.
    for name in ('requests.jsonl','model-responses.jsonl'):
        if not (output/name).exists():raise ValueError('raw model archive missing')
    bundle={'input':descriptor(output,'input.json'),'request':descriptor(output,'requests.jsonl'),
            'response':descriptor(output,'model-responses.jsonl')}
    gate={'producer':'production_task_gate' if request['task_level'] else 'production_gate',
          'input_sha256':bundle['input']['sha256'],'response_sha256':bundle['response']['sha256'],
          **{k:result[k] for k in ('accepted','false_accept','quality_score')}}
    if 'workflow' in result:
        gate['workflow']=result['workflow']
    ledger={'provenance':'synthetic' if meter.testing else 'real_model',**acct,
            **{k:result[k] for k in ('config_sha256','screenshot_sha256','model')},
            'input_sha256':bundle['input']['sha256'],'request_sha256':bundle['request']['sha256'],
            'response_sha256':bundle['response']['sha256'],'runtime_sha256':request['runtime_sha256'],
            'policy_id':request['version']['policy_id']}
    write_json(output/'gate.json',gate);write_json(output/'ledger.json',ledger)
    bundle.update(gate=descriptor(output,'gate.json'),ledger=descriptor(output,'ledger.json'))
    write_json(output/'bundle.json',bundle)
    return bundle

def evaluate(request, meter_factory=make_meter, environment_factory=None, agent_factory=None):
    if (not isinstance(request,dict) or not isinstance(request.get('output_dir'),str)
            or not Path(request['output_dir']).is_absolute()):
        raise ValueError('absolute output directory required')
    output=Path(request['output_dir'])
    output.mkdir(parents=True,exist_ok=True)
    transport_files={'runner-request.json','runner.stdout.log','runner.stderr.log'}
    if any(p.name not in transport_files or not p.is_file() for p in output.iterdir()):
        raise ValueError('fresh output directory required')
    transport_request=output/'runner-request.json'
    if transport_request.exists() and json.loads(transport_request.read_bytes()) != request:
        raise ValueError('worker request differs from runner input')
    meter=None
    def tracked_meter(config, directory):
        nonlocal meter
        meter=meter_factory(config,directory)
        return meter
    try:
        validate_request(request)
        main_coverage_proof=None
        if request['allow_live'] and meter_factory is make_meter and request['case'].get('intervention_scope')=='main_workflow':
            from python.main_workflow_evaluation import validate_paid_main_request
            main_coverage_proof=validate_paid_main_request(request)
        if request['allow_live'] is not True and meter_factory is make_meter:
            raise ValueError('live model calls require allow_live=true')
        if request['task_level'] and not request['allow_live'] and environment_factory is None:
            raise ValueError('real environment launch requires allow_live=true')
        write_json(output/'evaluation-request.json',request)
        if request['task_level']:
            result=run_task_case(request,output,tracked_meter,environment_factory,agent_factory)
        elif request['case'].get('intervention_scope')=='main_workflow':
            from python.main_workflow_evaluation import run_main_local
            result=run_main_local(request,output,tracked_meter,coverage_proof=main_coverage_proof)
        else:result=run_local(request,output,tracked_meter)
        meter=result['meter'];write_bundle(request,output,result)
        return {'status':'complete',**accounting(meter)}
    except BaseException as error:
        meter=getattr(error,'evaluation_meter',meter)
        write_json(output/'failure.json',{'error_type':type(error).__name__,'reason':str(error)[:1500]})
        raise
    finally:
        write_json(output/'accounting.json',accounting(meter))

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--request',required=True)
    args=parser.parse_args()
    try:
        result=evaluate(json.loads(Path(args.request).read_bytes()))
        print(json.dumps(result))
    except BaseException as error:
        if isinstance(error,(KeyboardInterrupt,SystemExit)):raise
        print(type(error).__name__+': '+str(error)[:1500],file=sys.stderr)
        return 1
    return 0

if __name__=='__main__':sys.exit(main())
