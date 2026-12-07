"""Versioned candidate data; one bounded interpreter owns role dispatch."""
from copy import deepcopy
from hashlib import sha256
import json
from .procedures import validate_procedures, default_procedures, require_acyclic
from .strategies import validate_strategies

ROLES = {'converter', 'planner', 'solver', 'monitor', 'critic'}
CONDITIONS = {'always', 'replan', 'no_progress', 'evidence_missing', 'blocked'}
INPUTS = {'task', 'plan', 'recent', 'subgoals', 'failures', 'monitor'}


class Workflow:
    def __init__(self, spec):
        self._spec = deepcopy(spec)
        if not isinstance(spec,dict) or set(spec) != {'version', 'routes', 'strategies', 'memory', 'procedures', 'signals'} or type(spec['version']) is not int or spec['version'] != 3:
            raise ValueError('SAGE_v6 workflow schema version 3 required; regenerate candidates with structured strategies')
        validate_procedures(spec['procedures'])
        if not isinstance(spec['signals'],dict) or set(spec['signals'])!={'idle_threshold','visual_threshold'} or any(type(v) is not int or not 1<=v<=6 for v in spec['signals'].values()):
            raise ValueError('signal thresholds must be integers in 1..6')
        if not isinstance(spec['routes'],dict) or set(spec['routes']) != {'begin', 'advance', 'recover', 'finish'}:
            raise ValueError('four workflow entries required')
        validate_strategies(spec['strategies'])
        if not isinstance(spec['memory'],dict) or set(spec['memory']) != {'recent_frames', 'evidence_frames', 'context'}:
            raise ValueError('invalid memory policy')
        for key in ('recent_frames', 'evidence_frames'):
            if type(spec['memory'][key]) is not int or not 1 <= spec['memory'][key] <= 32:
                raise ValueError('frame budget must be 1..32')
        context = spec['memory']['context']
        if not isinstance(context,dict) or set(context) != ROLES or any(
                not isinstance(v,list) or any(not isinstance(k,str) or k not in INPUTS for k in v)
                or len(v)!=len(set(v)) for v in context.values()):
            raise ValueError('explicit per-role context selection required')
        reached_roles = set()
        for event, nodes in spec['routes'].items():
            if not isinstance(nodes, list) or not 1 <= len(nodes) <= 24:
                raise ValueError('route needs 1..24 nodes')
            reachable = {0}
            for i, node in enumerate(nodes):
                if (not isinstance(node,dict) or set(node) != {'role', 'when', 'yes', 'no'}
                        or not isinstance(node['role'],str) or not isinstance(node['when'],str)
                        or node['role'] not in ROLES or node['when'] not in CONDITIONS):
                    raise ValueError('invalid node')
                for edge in ('yes', 'no'):
                    target = node[edge]
                    if target is not None and (type(target) is not int or not 0 <= target < len(nodes)):
                        raise ValueError('edge outside route')
                if node['role'] in {'solver', 'critic'} and (node['when'] != 'always' or node['yes'] is not None or node['no'] is not None):
                    raise ValueError('terminal role must be unconditional')
                if event == 'finish' and node['role'] != 'critic':
                    raise ValueError('finish must independently review with Critic')
                if event != 'finish' and node['role'] == 'critic':
                    raise ValueError('Critic is reserved for terminal review')
                if event != 'begin' and node['role'] == 'converter':
                    raise ValueError('task contract cannot be replaced mid-episode')
                if node['role'] == 'converter' and i != 0:
                    raise ValueError('Converter may initialize goals only once')
                if event == 'begin' and 0 in (node['yes'],node['no']):
                    raise ValueError('cannot return to Converter and reset goals')
                if node['role'] not in {'solver','critic'}:
                    live_edges = ('yes',) if node['when']=='always' else ('yes','no')
                    if any(node[e] is None for e in live_edges):
                        raise ValueError('nonterminal branch needs a successor')
            def successors(node):
                if node['role'] in {'solver','critic'}:
                    return []
                return [node[e] for e in (('yes',) if node['when']=='always' else ('yes','no'))]
            reachable = {0}
            for _ in nodes:
                reachable |= {target for i,n in enumerate(nodes) if i in reachable for target in successors(n)}
            if len(reachable) != len(nodes):
                raise ValueError('unreachable candidate nodes')
            require_acyclic({i: successors(n) for i, n in enumerate(nodes)}, f'{event} route')
            terminal = 'critic' if event == 'finish' else 'solver'
            if not any(n['role'] == terminal for n in nodes):
                raise ValueError('route lacks terminal role')
            exits = {i for i,n in enumerate(nodes) if n['role'] == terminal}
            for _ in nodes:
                exits |= {i for i,n in enumerate(nodes) if any(target in exits for target in successors(n))}
            if len(exits) != len(nodes):
                raise ValueError('every node needs a potential exit to terminal')
            if event == 'begin' and (nodes[0]['role'] != 'converter' or nodes[0]['when'] != 'always'):
                raise ValueError('begin must extract original obligations')
            reached_roles.update(n['role'] for n in nodes)
        if reached_roles != ROLES:
            raise ValueError('retain all five roles')

    def to_dict(self):
        return deepcopy(self._spec)

    @property
    def identity(self):
        return sha256(json.dumps(self._spec, sort_keys=True).encode()).hexdigest()

    @classmethod
    def from_dict(cls, value):
        return cls(value)

    @classmethod
    def load(cls, path):
        from pathlib import Path
        from .core import object_reply
        value = object_reply(Path(path).read_text(encoding='utf-8-sig'))
        return cls(value.get('workflow', value))

    @property
    def finish(self):
        return ('critic',)

    def dispatch(self, event, signals, invoke, record):
        nodes = self._spec['routes'][event]
        index = 0
        for visit in range(48):
            node = nodes[index]
            active = node['when'] == 'always' or bool(signals().get(node['when']))
            record('policy_node', policy_id=self.identity, trigger=event, node=index,
                   role=node['role'], condition=node['when'], active=active)
            if active:
                if node['role'] in {'solver', 'critic'}:
                    return
                invoke(node['role'])
            index = node['yes' if active else 'no']
            if index is None:
                raise ValueError('route ended without terminal role')
        raise ValueError('workflow transition budget exhausted')


def default_workflow():
    def route(items):
        return [dict(role=role, when=condition, yes=i+1 if i+1<len(items) else None,
                     no=i+1 if i+1<len(items) else None) for i,(role,condition) in enumerate(items)]
    return Workflow(dict(version=3, procedures=default_procedures(),
        signals={'idle_threshold':2,'visual_threshold':2}, routes={
        'begin':route([('converter','always'),('planner','always'),('solver','always')]),
        'advance':route([('monitor','always'),('planner','replan'),('solver','always')]),
        'recover':route([('monitor','always'),('planner','always'),('solver','always')]),
        'finish':route([('critic','always')])}, strategies={}, memory={
            'recent_frames':6,'evidence_frames':16,
            'context':{role:sorted(INPUTS) for role in ROLES}}))
