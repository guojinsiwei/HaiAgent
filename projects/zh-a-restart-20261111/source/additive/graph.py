"""Small, inspectable workflow graph, independent of the legacy JZ runtime.

ZH permits conditional edges and intermediate Solver drafts. All paths finish
at an unconditional Solver; only its final action is dispatched by the runner.
Graphs are finite DAGs, bounded by the same absolute request/visit budget.
"""

from copy import deepcopy


FEATURE_KEYS = ("exploration", "local_memory", "task_memory", "workflow_evolution")
ROLES = frozenset(("converter", "monitor", "planner", "remember", "solver"))
CONDITIONS = frozenset(("always", "has_transition", "needs_plan", "stalled"))
ROLE_FEATURE = {
    "converter": "exploration",
    "monitor": "exploration",
    "planner": "exploration",
    "remember": "local_memory",
    "solver": None,
}


def validate_features(features):
    """Reject unknown switches and truthy strings such as ``'false'``."""
    if not isinstance(features, dict) or set(features) != set(FEATURE_KEYS):
        raise ValueError("features must contain exactly: " + ", ".join(FEATURE_KEYS))
    if any(type(features[key]) is not bool for key in FEATURE_KEYS):
        raise ValueError("all feature switches must be booleans")
    return deepcopy(features)


def initial_graph():
    """Return a fresh common starting graph for all six experimental arms."""
    return {
        "entry": "convert",
        "max_visits": 32,
        "nodes": [
            {"id": "convert", "role": "converter", "when": "always", "next": "monitor"},
            {"id": "monitor", "role": "monitor", "when": "has_transition", "next": "plan"},
            {"id": "plan", "role": "planner", "when": "needs_plan", "next": "remember"},
            {"id": "remember", "role": "remember", "when": "has_transition", "next": "solve"},
            {"id": "solve", "role": "solver", "when": "always", "next": None},
        ],
    }


def solver_seed_graph():
    """Minimal executable starting graph; the role pool is not preinstalled."""
    return {'entry':'solve','max_visits':32,'nodes':[
        {'id':'solve','role':'solver','when':'always','next':None}]}


def starting_graph(config):
    return solver_seed_graph() if config.get('design')=='solver_seed_v1' else initial_graph()


def validate_graph(graph):
    """Validate the complete declarative schema and return a defensive copy.

    No Python expressions, arbitrary tools, prompts, feature overrides, or
    extra metadata are executed by a graph. Disabled roles remain disabled
    even when a learned graph contains nodes for them.
    """
    if not isinstance(graph, dict) or set(graph) != {"entry", "max_visits", "nodes"}:
        raise ValueError("graph must contain exactly entry, max_visits, nodes")
    maximum = graph["max_visits"]
    if type(maximum) is not int or not 1 <= maximum <= 32:
        raise ValueError("graph max_visits must be an integer in [1, 32]")
    nodes = graph["nodes"]
    if not isinstance(nodes, list) or not nodes or len(nodes) > maximum:
        raise ValueError("graph requires 1..max_visits nodes")
    by_id = {}
    solvers = []
    for node in nodes:
        if not isinstance(node, dict) or set(node) != {"id", "role", "when", "next"}:
            raise ValueError("each graph node must contain exactly id, role, when, next")
        node_id = node["id"]
        if not isinstance(node_id, str) or not node_id or len(node_id) > 80:
            raise ValueError("graph node id must be a nonempty string of at most 80 characters")
        if node_id in by_id:
            raise ValueError("duplicate graph node id: " + node_id)
        if not isinstance(node["role"], str) or node["role"] not in ROLES:
            raise ValueError("unknown graph role")
        if not isinstance(node["when"], str) or node["when"] not in CONDITIONS:
            raise ValueError("unknown graph predicate")
        successor = node["next"]
        targets = _targets(successor)
        if node["role"] == "solver":
            solvers.append(node_id)
        if successor is None and (node["role"] != "solver" or node["when"] != "always"):
            raise ValueError("every terminal must be an unconditional solver")
        by_id[node_id] = node
    if not solvers:
        raise ValueError("graph must contain a solver")
    entry = graph["entry"]
    if not isinstance(entry, str) or entry not in by_id:
        raise ValueError("graph entry must reference an existing node")
    for node in nodes:
        if any(target not in by_id for target in _targets(node['next'])):
            raise ValueError("graph next references an unknown node")
    visited = set()
    visiting = set()
    def visit(current):
        if current in visiting:
            raise ValueError("graph cycles are unsupported")
        if current in visited:return
        visiting.add(current)
        for target in _targets(by_id[current]['next']):visit(target)
        visiting.remove(current)
        visited.add(current)
    visit(entry)
    if visited != set(by_id):
        raise ValueError("all graph nodes must be reachable from entry")
    return deepcopy(graph)


def _targets(edge):
    if edge is None:return []
    if isinstance(edge, str) and edge:return [edge]
    if (isinstance(edge, dict) and set(edge)=={'condition','true','false'}
            and isinstance(edge['condition'],str) and edge['condition'] in CONDITIONS
            and all(isinstance(edge[k],str) and edge[k] for k in ('true','false'))):
        return [edge['true'],edge['false']]
    raise ValueError('next must be a node ID, null, or {condition,true:node ID,false:node ID}')


def _condition_holds(condition, state):
    if condition == "always":
        return True
    value = state.get(condition, False)
    if type(value) is not bool:
        raise ValueError("workflow state predicate must be boolean: " + condition)
    return value


def execution_signature(graph):
    """Use traversal order, ignoring node labels and serialization order."""
    graph = validate_graph(graph)
    nodes = {node["id"]: node for node in graph["nodes"]}
    cache = {}
    def signature(cursor):
        if cursor is None:return None
        if cursor in cache:return cache[cursor]
        node=nodes[cursor];edge=node['next']
        if isinstance(edge,dict):
            yes=signature(edge['true'])
            if edge['condition']=='always':successor=yes
            else:
                no=signature(edge['false'])
                successor=yes if yes==no else ('branch',edge['condition'],yes,no)
        else:successor=signature(edge)
        cache[cursor]=(node['role'],node['when'],successor)
        return cache[cursor]
    return signature(graph['entry'])


def iter_roles(graph, features, state):
    """Yield enabled node dictionaries, rereading mutable state between roles.

    The caller runs each yielded role and updates ``state`` before requesting
    the next node. The graph and switches are snapshotted for this iteration;
    candidate publication cannot mutate an in-flight workflow.
    """
    frozen_graph = validate_graph(graph)
    frozen_features = validate_features(features)
    if not isinstance(state, dict):
        raise ValueError("workflow state must be a mutable dictionary")
    nodes = {node["id"]: node for node in frozen_graph["nodes"]}
    current = frozen_graph["entry"]
    visited = 0
    while current is not None:
        visited += 1
        if visited > frozen_graph["max_visits"]:
            raise RuntimeError("workflow visit limit exceeded")
        node = nodes[current]
        feature = ROLE_FEATURE[node["role"]]
        if (feature is None or frozen_features[feature]) and _condition_holds(node["when"], state):
            yield deepcopy(node)
        edge=node['next']
        current=(edge['true'] if _condition_holds(edge['condition'],state) else edge['false']) if isinstance(edge,dict) else edge
