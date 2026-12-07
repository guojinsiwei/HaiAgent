"""Typed local programs. No arbitrary code, hidden GUI calls or extra agent roles."""
from copy import deepcopy
from .core import object_reply
from .session import Halt

ROLE_OPERATIONS = {
    'converter': {'reason','invoke'},
    'planner': {'reason','select_evidence','revise_goals','invoke'},
    'monitor': {'reason','select_evidence','invoke'},
    'solver': {'reason','select_evidence','invoke'},
    'critic': {'reason','select_evidence','invoke'},
}
CONDITIONS = {'always','replan','no_progress','blocked','evidence_missing',
              'has_diagnosis','has_evidence','goals_changed','review_phase'}

INSTRUCTIONS = {
    'reason': 'Perform a local diagnosis for your named role using the original task and visible evidence. '
              'Return JSON {diagnosis:string,next_step:string,evidence_frames:[frame_id]}. '
              'Cite only observed_frame_ids actually attached to THIS request. Historical frame IDs in '
              'checkpoints or recent actions are not shown evidence. If an earlier screen is not attached, '
              'do not cite it as observed. Do not execute an action, assert task completion, or change the task.',
    'select_evidence': 'Select useful archived screenshots for your named role. '
              'Return JSON {frames:[frame_id],reason:string}, at most 4 distinct IDs from available_frames. '
              'This is a request to view evidence, not a claim about unseen pixels.',
    'revise_goals': 'Refine the implementation plan without changing original obligations. '
              'Return JSON {operations:[...]}. At most 8 operations. '
              'split: {op:"split",target:"existing leaf id",items:["step",...]}, 2..6 steps. '
              'merge: {op:"merge",targets:["sibling leaf id",...],item:"combined step"}, 2..6 siblings. '
              'dependencies: {op:"dependencies",target:"existing id",requires:["existing id",...]}. '
              'Runtime generates new IDs. Never delete/merge original root obligations, mark goals complete, '
              'or create circular dependencies. Empty operations is valid. Splits must preserve the parent obligation.',
}


class UnshownEvidence(ValueError):
    """Valid references to retained images that must be shown before reasoning."""
    def __init__(self, frames):
        self.frames=tuple(frames)
        super().__init__('reason cited retained screenshots not shown in this request')


def default_procedures():
    return {r:[dict(op='invoke',when='always',yes=None,no=None,error=None)] for r in ROLE_OPERATIONS}


def require_acyclic(edges, label):
    """Every possible branch must terminate, including skipped and error paths."""
    active, visited = set(), set()
    def visit(index):
        if index in active:
            raise ValueError(f'{label} cycle; express bounded retries as separate nodes')
        if index in visited:
            return
        active.add(index)
        for target in edges[index]:
            visit(target)
        active.remove(index)
        visited.add(index)
    for index in edges:
        visit(index)


def validate_procedures(programs):
    if not isinstance(programs,dict) or set(programs)!=set(ROLE_OPERATIONS):
        raise ValueError('one explicit local procedure per permanent role required')
    for role,nodes in programs.items():
        if not isinstance(nodes,list) or not 1<=len(nodes)<=12:
            raise ValueError('local procedure requires 1..12 nodes')
        edges={}
        for i,n in enumerate(nodes):
            if not isinstance(n,dict) or set(n)!={'op','when','yes','no','error'}:
                raise ValueError('local node requires op/when/yes/no/error')
            if not isinstance(n['op'],str) or n['op'] not in ROLE_OPERATIONS[role] or not isinstance(n['when'],str) or n['when'] not in CONDITIONS:
                raise ValueError('operation or condition outside role interface')
            if n['op']=='invoke':
                if n['when']!='always' or any(n[k] is not None for k in ('yes','no','error')):
                    raise ValueError('invoke is unconditional and terminal')
                edges[i]=[]
            else:
                if any(type(n[k]) is not int or not 0<=n[k]<len(nodes) for k in ('yes','no','error')):
                    raise ValueError('local branch must address an existing node')
                edges[i]=[n['yes'],n['error']] + ([] if n['when']=='always' else [n['no']])
        reached={0}
        for _ in nodes:reached|={t for i in list(reached) for t in edges[i]}
        if len(reached)!=len(nodes):raise ValueError('unreachable local node')
        require_acyclic(edges, f'{role} local procedure')
        exits={i for i,n in enumerate(nodes) if n['op']=='invoke'}
        for _ in nodes:exits|={i for i in edges if any(t in exits for t in edges[i])}
        if len(exits)!=len(nodes):raise ValueError('local procedure needs a possible invoke exit')


def execute(nodes, context, signals, operation, invoke, record):
    """One typed interpreter; context lives only for this role invocation."""
    index=0
    for visit in range(16):
        node=nodes[index]
        active=node['when']=='always' or bool(signals(context).get(node['when']))
        record('local_node',node=index,operation=node['op'],condition=node['when'],active=active)
        if not active:
            index=node['no'];continue
        if node['op']=='invoke':return invoke(context)
        try:
            operation(node['op'],context)
        except (ValueError,TypeError,KeyError) as exc:
            record('local_operation_error',operation=node['op'],detail=str(exc))
            context['local_error']=str(exc)
            index=node['error']
        else:index=node['yes']
    raise Halt('local_limit','role procedure exceeded 16 transitions; no implicit extra calls')


def validate_reply(op, text, shown, available):
    value=object_reply(text)
    if op=='reason':
        if set(value)!={'diagnosis','next_step','evidence_frames'} or any(
                not isinstance(value[k],str) or not value[k].strip() or len(value[k])>4000 for k in ('diagnosis','next_step')):
            raise ValueError('local diagnosis requires bounded diagnosis/next_step')
        frames=value['evidence_frames'];allowed=shown
    elif op=='select_evidence':
        if set(value)!={'frames','reason'} or not isinstance(value['reason'],str) or not value['reason'].strip() or len(value['reason'])>4000:
            raise ValueError('evidence selection requires frames/reason')
        frames=value['frames'];allowed=available
    elif op=='revise_goals':
        if set(value)!={'operations'} or not isinstance(value['operations'],list) or len(value['operations'])>8:
            raise ValueError('bounded goal operations required')
        return deepcopy(value)
    else:raise ValueError('unknown local operation')
    if not isinstance(frames,list) or len(frames)>4 or any(not isinstance(f,str) for f in frames) or len(set(frames))!=len(frames):
        raise ValueError('invalid evidence references')
    if op=='reason' and set(frames)-set(shown):
        if not set(frames)<=set(available):raise ValueError('reason cited unavailable evidence')
        raise UnshownEvidence(frames)
    if not set(frames)<=set(allowed):raise ValueError('invalid evidence references')
    return deepcopy(value)
