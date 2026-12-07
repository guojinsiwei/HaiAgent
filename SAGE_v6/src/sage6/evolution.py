"""Learn candidate workflows from development traces, with paired evaluation."""
from dataclasses import asdict, dataclass
from pathlib import Path
import json
import math

from .workflow import Workflow
from .strategies import strategy_schema
from .accounting import summarize_provider


EPISODE_STATUSES = {'verified', 'infeasible', 'blocked', 'unverified', 'stalled',
                    'action_limit', 'call_limit', 'time_limit', 'protocol_error', 'local_limit'}


@dataclass(frozen=True)
class Trial:
    task_id: str
    split: str
    policy_id: str
    comparison_key: str
    score: float
    tokens: int
    activations: int
    episode_status: str = 'unknown'

    def __post_init__(self):
        if any(not isinstance(v,str) or not v.strip() for v in
               (self.task_id,self.policy_id,self.comparison_key)):
            raise ValueError('nonempty trial identities required')
        if self.split not in {'train','validation','test'}:
            raise ValueError('invalid trial split')
        if type(self.score) not in (int,float) or not math.isfinite(self.score) or not 0<=self.score<=1:
            raise ValueError('complete finite official grade required')
        if type(self.tokens) is not int or self.tokens<0 or type(self.activations) is not int or self.activations<1:
            raise ValueError('known usage and real policy activation required')
        if not isinstance(self.episode_status,str) or self.episode_status not in EPISODE_STATUSES | {'unknown'}:
            raise ValueError('invalid trial episode status')

    @classmethod
    def from_run(cls, directory):
        directory=Path(directory)
        result=json.loads((directory/'result.json').read_text(encoding='utf-8'))
        grade=json.loads((directory/'grade.json').read_text(encoding='utf-8'))
        if grade.get('run_id')!=result['run_id'] or grade.get('task_id')!=result['task_id']:
            raise ValueError('grade identity mismatch')
        if grade.get('status')!='graded' or grade.get('cleaned') is not True or grade.get('cleanup_errors'):
            raise ValueError('official grading and resource cleanup required')
        if grade.get('project_tokens')!=result.get('project_tokens'):
            raise ValueError('grade/result accounting mismatch')
        status=result.get('status')
        if status not in EPISODE_STATUSES:
            raise ValueError('completed method episode required; engineering failures cannot be trials')
        if grade.get('episode_status',status)!=status:
            raise ValueError('grade/result episode status mismatch')
        if result.get('unknown_usage',0) or result.get('repair_unknown_usage',0):
            raise ValueError('known provider usage required')
        if Workflow(result['graph']).identity!=result['graph_id']:
            raise ValueError('result workflow identity mismatch')
        events=[json.loads(s) for s in (directory/'events.jsonl').read_text(encoding='utf-8').splitlines()]
        if result.get('calls',0)>0 or any(e['event']=='request' for e in events):
            usage=summarize_provider(directory/'events.jsonl')
            if usage['total']['unknown_calls'] or usage['project']['tokens']!=result['project_tokens']:
                raise ValueError('complete matching provider usage required')
            if 'calls' in result and result['calls']!=usage['total']['calls']:
                raise ValueError('result/provider call count mismatch')
        activations=sum(e['event']=='policy_node' and e.get('active') is True and
                        e.get('policy_id')==result['graph_id'] for e in events)
        return cls(result['task_id'],result['split'],result['graph_id'],result['comparison_key'],
                   grade['score'],result['project_tokens'],activations,status)


def experience(directory):
    """Preserve causal context without copying test evidence into learning."""
    directory = Path(directory)
    result = json.loads((directory/'result.json').read_text(encoding='utf-8'))
    if result['split'] != 'train':
        raise ValueError('Only training traces may produce proposal experience')
    trial=Trial.from_run(directory)
    events = [json.loads(line) for line in (directory/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    allowed = {'dispatch','effect','subgoals','completion_rejected','invalid_action',
               'invalid_role_reply','policy_node','end','local_node','local_operation',
               'local_operation_error','goal_revision','local_invoke'}
    selected = [e for e in events if e['event'] in allowed]
    # Keep both the ending and failure neighborhoods; include evidence references.
    indices = set(range(max(0,len(selected)-16),len(selected)))
    for i,e in enumerate(selected):
        if e['event'] in {'completion_rejected','invalid_action','invalid_role_reply','local_operation_error','goal_revision'}:
            indices.update(range(max(0,i-2),min(len(selected),i+2)))
    tasks=[e.get('state',{}).get('original_task') for e in events
           if e.get('event')=='request' and e.get('role')=='converter']
    return dict(task_id=result['task_id'], policy_id=result['graph_id'],
                task=tasks[0] if tasks else None, score=trial.score,
                status=result['status'], tokens=trial.tokens,
                segments=[selected[i] for i in sorted(indices)[-48:]])


def assess(parent, child, baseline, candidates, training_ids=()):
    def index(rows, identity):
        out={}
        for row in rows:
            if row.split != 'validation' or row.policy_id != identity or row.task_id in out:
                raise ValueError('invalid paired validation identities')
            if type(row.score) not in (int,float) or not math.isfinite(row.score) or not 0<=row.score<=1:
                raise ValueError('complete official grade required')
            if type(row.tokens) is not int or row.tokens<0 or not row.comparison_key or row.activations<1:
                raise ValueError('known usage, environment and policy activation required')
            if row.episode_status not in EPISODE_STATUSES:
                raise ValueError('complete non-engineering episode required')
            out[row.task_id]=row
        return out
    a,b=index(baseline,parent.identity),index(candidates,child.identity)
    if not a or a.keys()!=b.keys() or a.keys() & set(training_ids):
        raise ValueError('paired validation must be disjoint from training')
    if any(a[k].comparison_key!=b[k].comparison_key for k in a):
        raise ValueError('common experimental conditions differ')
    scores=[sum(r.score for r in rows.values()) for rows in (a,b)]
    full=[sum(r.score==1 for r in rows.values()) for rows in (a,b)]
    tokens=[sum(r.tokens for r in rows.values()) for rows in (a,b)]
    protocol_failures=sorted(k for k,row in b.items() if row.episode_status in {'protocol_error'})
    policy_failures = sorted(k for k, row in b.items() if row.episode_status == 'local_limit')
    quality_gain=full[1]-full[0]>=2 and tokens[1]*100<=tokens[0]*115
    efficiency_gain=tokens[0]>0 and tokens[1]*100<=tokens[0]*90
    return dict(approved=parent.identity!=child.identity and scores[1]>=scores[0] and full[1]>=full[0]
                and not policy_failures and (quality_gain or efficiency_gain), scores=scores, full_successes=full,
                tokens=tokens, candidate_protocol_failures=protocol_failures, candidate_policy_failures=policy_failures,
                success_gain=full[1]-full[0],quality_gain=quality_gain,efficiency_gain=efficiency_gain,
                development_only=True,production_ready=False,requires_confirmation=True,
                scope='development candidate selection; independent campaign confirmation required')


def evolve(parent, training_directories, validation_ids, propose, evaluate, out):
    """propose(state)->dict; evaluate(task, Workflow)->Trial. Caller meters both."""
    evidence=[experience(p) for p in training_directories]
    ids=list(validation_ids);train={e['task_id'] for e in evidence}
    if not evidence or not ids or len(set(ids))!=len(ids) or train & set(ids):
        raise ValueError('nonempty disjoint training/validation required')
    if len(train)!=len(evidence) or any(e['policy_id']!=parent.identity for e in evidence):
        raise ValueError('training needs unique tasks evaluated under the parent policy')
    root=Path(out);root.mkdir(parents=True,exist_ok=False)
    def save(name,value):
        with (root/name).open('x',encoding='utf-8') as stream:
            json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)
    state=dict(parent=parent.to_dict(),experience=evidence,strategy_options=strategy_schema(),
               instruction='Return {workflow, hypothesis}. Evolve executable local role procedures, conditional role nodes, '
               'goal decomposition/dependencies, evidence retrieval or structured strategy preferences from strategy_options. '
               'Every local/route branch must terminate; no cycles, including skipped and error branches. '
               'Express bounded retries as separate nodes within existing node limits. '
               'Keep five roles, output contracts, termination actions, goal IDs, verification checks and budgets. '
               'Explain expected activation and process effect; no benchmark answer memorization.')
    save('intent.json',state)
    proposal=propose(state);save('proposal.json',proposal)
    if not isinstance(proposal,dict) or set(proposal)!={'workflow','hypothesis'} or not isinstance(proposal['hypothesis'],str) or not proposal['hypothesis'].strip():
        raise ValueError('candidate requires an explicit mechanism hypothesis')
    child=Workflow(proposal['workflow'])
    if child.identity==parent.identity:raise ValueError('unchanged candidate')
    groups={'parent':[],'candidate':[]}
    # Alternate order per pair to avoid always evaluating the child later.
    for i,tid in enumerate(ids):
        order=[('parent',parent),('candidate',child)]
        if i%2:order.reverse()
        for label,policy in order:
            save(f'{i}-{label}-intent.json',dict(task=tid,policy_id=policy.identity))
            trial=evaluate(tid,policy)
            if trial.task_id!=tid:raise ValueError('evaluation returned wrong task')
            save(f'{i}-{label}-result.json',asdict(trial));groups[label].append(trial)
    review=assess(parent,child,groups['parent'],groups['candidate'],train)
    save('review.json',review)
    save('selected.json',dict(workflow=(child if review['approved'] else parent).to_dict(),
                             development_only=True,production_ready=False,requires_confirmation=True))
    return review
