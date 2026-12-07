"""Full graph contract shared by both initializations and all evolution."""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import json,subprocess
ROOT=Path(__file__).resolve().parents[1]
FEATURE_KEYS=('exploration','local_memory','task_memory','workflow_evolution')
ROLES=frozenset(('converter','monitor','planner','critic','solver'))
CONDITIONS=frozenset(('always','contract_needed','planner_contract','hld_critic','verification_active','verification_ready','verification_complete','check_ready','has_verification_evidence','audit_supported','pending_semantics','evidence_retrieved','last_role_failed','monitor_latest_ineffective','monitor_stalled'))
ROLE_FEATURE={r:'exploration' for r in ROLES};ROLE_FEATURE['solver']=None

def native(code,value=None):
    p=subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,input=json.dumps(value,ensure_ascii=False),text=True,encoding='utf-8',capture_output=True,timeout=45)
    if p.returncode:raise ValueError(p.stderr[-6000:])
    return json.loads(p.stdout)

def validate_features(features):
    if set(features)!=set(FEATURE_KEYS) or any(type(v) is not bool for v in features.values()):raise ValueError('four explicit boolean features required')
    return deepcopy(features)

@lru_cache(maxsize=256)
def _validate(encoded):
    return native("import fs from 'node:fs';import {validateMainWorkflow} from './yz_source/src/main-workflow.mjs';console.log(JSON.stringify(validateMainWorkflow(JSON.parse(fs.readFileSync(0,'utf8')))));",json.loads(encoded))

def validate_graph(graph):return deepcopy(_validate(json.dumps(graph,sort_keys=True,ensure_ascii=False)))

def solver_seed_graph():
    return validate_graph(dict(schema_version=1,hook='agent_main',entry='solver',max_steps=96,max_role_calls=16,max_solver_calls=4,max_model_requests=32,nodes=[
        dict(id='solver',type='solver',on_action='dispatch',on_done='capture',on_fail='recover',on_error='recover'),
        dict(id='recover',type='recover',kind='solver_protocol',next='solver'),
        dict(id='dispatch',type='dispatch',on_success='await_observation',on_failure='recover'),
        dict(id='await_observation',type='yield',next='solver'),
        dict(id='capture',type='capture_completion',on_success='finish',on_failure='recover'),
        dict(id='finish',type='finalize',mode='solver_success',on_success='end',on_failure='recover'),dict(id='end',type='end')]))

def initial_graph():
    graph=native("import {BASE_MAIN_WORKFLOW as g} from './yz_source/src/main-workflow.mjs';console.log(JSON.stringify(g));")
    planner=next(n for n in graph['nodes'] if n['id']=='planner');planner['on_failure']='planner_evidence'
    graph['nodes'] += [dict(id='planner_evidence',type='retrieve_evidence',source='missing_role_evidence',role='planner',max_items=4,next='planner_retry_gate'),dict(id='planner_retry_gate',type='branch',condition={'kind':'evidence_retrieved'},on_true='planner_retry',on_false='review_pending'),dict(id='planner_retry',type='role',role='planner',stage=None,on_success='review_pending',on_failure='review_pending')]
    return validate_graph(graph)

def starting_graph(config):return solver_seed_graph() if config.get('initialization','A')=='A' else initial_graph()
def execution_signature(graph):return json.dumps(validate_graph(graph),sort_keys=True,separators=(',',':'))
def iter_roles(*args):raise RuntimeError('Full graph requires native state/evidence host')

def graph_schema():
    return dict(keys=['schema_version','hook','entry','max_steps','max_role_calls','max_solver_calls','max_model_requests','nodes'],schema_version=1,hook='agent_main',roles=list(sorted(ROLES)),conditions=sorted(CONDITIONS),
        node_schemas={
          'role':dict(id='unique',type='role',role='converter|planner|monitor|critic',stage='null; planner optionally contract; critic plan|verify|check|audit|review|verdict',on_success='node',on_failure='node'),
          'solver':dict(id='unique',type='solver',on_action='node',on_done='node',on_fail='recovery node',on_error='recovery node'),
          'branch':dict(id='unique',type='branch',condition={'kind':'condition; scheduled/role_failed also require role'},on_true='node',on_false='node'),
          'retrieve_evidence':dict(id='unique',type='retrieve_evidence',source='missing_role_evidence|recent_route',role='planner|monitor',max_items='integer1..4',next='node'),
          'recover':dict(id='unique',type='recover',kind='contract|solver_protocol|solver_failure|verification_protocol',next='node'),
          'review_contract':dict(id='unique',type='review_contract',on_success='node',on_failure='node'),
          'capture_completion':dict(id='unique',type='capture_completion',on_success='node',on_failure='node'),
          'dispatch':dict(id='unique',type='dispatch',on_success='node',on_failure='node'),
          'yield':dict(id='unique',type='yield',next='node'),
          'finalize':dict(id='unique',type='finalize',mode='success (Critic verified) | solver_success (current Solver claim)',on_success='end node',on_failure='recovery node'),
          'end':dict(id='unique',type='end')},
        constraints='All nodes reachable and have a state-feasible completion path from a fresh task. Produce a reviewed goal contract before any Critic verification. Start verification before testing verification_ready. A Monitor-derived predicate cannot be the sole first-call trigger of Monitor. Cycles allowed within <=64nodes, <=96steps, <=16role calls, <=4solver calls, <=64model requests per frame. Global150model/GUI/time limits cannot change. No failure terminal. All terminal outputs require current completion capture. Task-memory learning disabled.',solver_example=solver_seed_graph(),full_example=initial_graph())

def runtime_version(version):
    # Collaboration hypotheses stay in learner/registry; Graph is their executable manifestation.
    if version.get('task_experiences'):raise ValueError('cross-task task memory disabled')
    g=validate_graph(version['graph'])
    config=native("import fs from 'node:fs';import {configId} from './yz_source/src/collaboration-experience.mjs';const workflow=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify({schema_version:1,mode:'enforce',experiences:[],workflow,version_id:configId([],null,workflow)}));",g)
    return dict(id=version['version_id'],policy_id=config['version_id'],experiences=[],workflow=g),config
