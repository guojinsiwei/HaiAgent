"""Strict six-arm configurations for the independent additive GUI agent."""

from copy import deepcopy

from .graph import FEATURE_KEYS, initial_graph, starting_graph, validate_features, validate_graph


def _features(*enabled):
    return {name: name in enabled for name in FEATURE_KEYS}


ARMS = {
    "baseline": _features(),
    "exploration": _features("exploration"),
    "local_memory": _features("local_memory"),
    "exploration_local": _features("exploration", "local_memory"),
    "task_memory": _features("exploration", "local_memory", "task_memory"),
    "full": _features(*FEATURE_KEYS),
}
_ARM_FEATURES = deepcopy(ARMS)
# Explicit counterfactual configuration for the authorized memory-only ablation.
_ARM_FEATURES["full_no_task_memory"] = _features("exploration", "local_memory", "workflow_evolution")
_FIELDS = {"arm", "features", "model", "reasoning_effort", "allow_live", "limits", "graph"}
_LIMIT_MAXIMUMS = {"max_steps": 1000, "max_requests": 10000, "max_seconds": 86400}
DEFAULT_LIMITS = {"max_steps": 30, "max_requests": 180, "max_seconds": 900}


def make_config(arm, model="glm-5.3-flash", *, design="legacy_additive_v1"):
    """Create an inert configuration; live execution always needs explicit opt-in."""
    if not isinstance(arm, str) or arm not in _ARM_FEATURES:
        raise ValueError("unknown additive arm")
    config = {
        "arm": arm,
        "features": deepcopy(_ARM_FEATURES[arm]),
        "model": model,
        "reasoning_effort": "low",
        "allow_live": False,
        "limits": deepcopy(DEFAULT_LIMITS),
        "graph": initial_graph(),
        "validation_tasks": [],
    }
    if design != 'legacy_additive_v1':config['design']=design
    config['graph']=starting_graph(config)
    return validate_config(config)


def validate_config(config):
    """Reject legacy flags, arm drift, and learned graphs in fixed-graph arms."""
    if (not isinstance(config, dict) or not _FIELDS.issubset(config)
            or set(config) - _FIELDS - {"validation_tasks", "task_manifest", "design"}):
        raise ValueError("config requires " + ", ".join(sorted(_FIELDS))
                         + "; validation_tasks and task_manifest are optional")
    arm = config["arm"]
    if not isinstance(arm, str) or arm not in _ARM_FEATURES:
        raise ValueError("unknown additive arm")
    features = validate_features(config["features"])
    design=config.get('design','legacy_additive_v1')
    if design not in ('legacy_additive_v1','solver_seed_v1','fullgraph_paired_v1'):raise ValueError('unknown experiment design')
    if features != _ARM_FEATURES[arm]:
        raise ValueError("feature switches do not match the declared experimental arm")
    model = config["model"]
    if not isinstance(model, str) or not model.strip() or model != model.strip():
        raise ValueError("model must be a nonempty model identifier without surrounding whitespace")
    if config["reasoning_effort"] != "low":
        raise ValueError("additive experiment uses the same low reasoning effort in every arm")
    if type(config["allow_live"]) is not bool:
        raise ValueError("allow_live must be boolean")
    limits = config["limits"]
    if not isinstance(limits, dict) or set(limits) != set(_LIMIT_MAXIMUMS):
        raise ValueError("limits require exactly max_steps, max_requests, max_seconds")
    for name, maximum in _LIMIT_MAXIMUMS.items():
        if type(limits[name]) is not int or not 1 <= limits[name] <= maximum:
            raise ValueError(name + " must be an integer in [1, " + str(maximum) + "]")
    validation_tasks = config.get("validation_tasks", [])
    if not isinstance(validation_tasks, list):
        raise ValueError("validation_tasks must be a list")
    task_ids = set()
    for task in validation_tasks:
        if not isinstance(task, dict) or set(task) != {"task_id", "split"}:
            raise ValueError("each validation task requires exactly task_id and split")
        task_id = task["task_id"]
        if not isinstance(task_id, str) or not task_id.strip() or task_id != task_id.strip():
            raise ValueError("validation task_id must be a nonempty identifier")
        if task_id in task_ids:
            raise ValueError("validation task IDs must be unique across both splits")
        task_ids.add(task_id)
        if not isinstance(task["split"], str) or task["split"] not in {"development", "validation"}:
            raise ValueError("validation task split must be development or validation")
    graph = validate_graph(config["graph"])
    if design=='solver_seed_v1' and graph != starting_graph(config):
        raise ValueError('solver-seed configuration must start with the common Solver-only graph')
    if not features["workflow_evolution"] and graph != starting_graph(config):
        raise ValueError("workflow evolution is disabled: this arm must use the common initial graph")
    result = deepcopy(config)
    result["features"] = features
    result["graph"] = graph
    result["validation_tasks"] = deepcopy(validation_tasks)
    manifest = config.get("task_manifest", [])
    if not isinstance(manifest, list):
        raise ValueError("task_manifest must be a list")
    seen_ids, seen_instances = set(), set()
    for row in manifest:
        if (not isinstance(row, dict) or set(row) != {"task_id", "split", "instance_sha256", "task_sha256"}
                or not isinstance(row["task_id"], str) or not row["task_id"].strip()
                or row["split"] not in ("train", "development", "validation", "heldout")
                or any(not isinstance(row[key], str) or len(row[key]) != 64
                       or any(c not in "0123456789abcdef" for c in row[key])
                       for key in ("instance_sha256", "task_sha256"))):
            raise ValueError("invalid frozen task manifest row")
        if row["task_id"] in seen_ids or row["instance_sha256"] in seen_instances:
            raise ValueError("duplicate task ID or benchmark instance in manifest")
        seen_ids.add(row["task_id"])
        seen_instances.add(row["instance_sha256"])
    if manifest:
        checks = [{"task_id": row["task_id"], "split": row["split"]} for row in manifest
                  if row["split"] in ("development", "validation")]
        if checks != validation_tasks:
            raise ValueError("validation tasks differ from the frozen manifest")
    result["task_manifest"] = deepcopy(manifest)
    return result


def make_solver_seed_config(arm,model='glm-5.3-flash'):
    """Public entry for the new six-arm, common weak-start experiment."""
    return make_config(arm,model=model,design='solver_seed_v1')
