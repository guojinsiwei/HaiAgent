"""Small, inspectable workflow graph, independent of the legacy JZ runtime.

Each node has one successor. Its predicate controls whether its role runs,
while traversal always follows ``next``. Graph versions can change ordering,
repeat non-solver roles, or change predicates. Every iteration ends in one
unconditional solver call. The next iteration receives a fresh observation.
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
        if successor is not None and (not isinstance(successor, str) or not successor):
            raise ValueError("graph next must be a node id or null")
        if node["role"] == "solver":
            solvers.append(node_id)
            if node["when"] != "always" or successor is not None:
                raise ValueError("solver must be unconditional and terminal")
        elif successor is None:
            raise ValueError("only solver may terminate an iteration")
        by_id[node_id] = node
    if len(solvers) != 1:
        raise ValueError("graph must contain exactly one solver")
    entry = graph["entry"]
    if not isinstance(entry, str) or entry not in by_id:
        raise ValueError("graph entry must reference an existing node")
    for node in nodes:
        if node["next"] is not None and node["next"] not in by_id:
            raise ValueError("graph next references an unknown node")
    visited = set()
    current = entry
    while current is not None:
        if current in visited:
            raise ValueError("graph cycles are unsupported")
        visited.add(current)
        current = by_id[current]["next"]
    if visited != set(by_id):
        raise ValueError("all graph nodes must be reachable from entry")
    return deepcopy(graph)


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
    signature = []
    cursor = graph["entry"]
    while cursor is not None:
        node = nodes[cursor]
        signature.append((node["role"], node["when"]))
        cursor = node["next"]
    return tuple(signature)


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
        current = node["next"]
        feature = ROLE_FEATURE[node["role"]]
        if feature is not None and not frozen_features[feature]:
            continue
        if _condition_holds(node["when"], state):
            yield deepcopy(node)
