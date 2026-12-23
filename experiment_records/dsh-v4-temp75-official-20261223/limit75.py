"""Branch-local Solver cap for the official DeepSeek temperature comparison."""
from functools import wraps
from pathlib import Path
from threading import Lock

CAP = 75
ROLES = frozenset(("solver", "agent", "main", "chat", "default", "completion"))
HERE = Path(__file__).resolve().parent


def _check(condition, message):
    if not condition:
        raise RuntimeError(message)


def install():
    """Install once in this comparison's own dispatcher, before starting workers."""
    import fork_gate as gate
    import host

    _check(all(Path(m.__file__).resolve().parent == HERE for m in (gate, host)),
           "refusing to modify a different experiment")
    _check(gate.SOLVER == ROLES, "Solver role set changed")
    if getattr(gate, "_limit75_handlers", None):
        _check(gate._limit75_handlers == (gate._respond, host.end_reason),
               "turn limit handlers changed")
        return

    respond = gate._respond
    end_reason = host.end_reason

    @wraps(respond)
    def bounded(job, audit, offline, state, q):
        _check(gate._plan is not None and gate._plan.get("turns") == CAP and
               job["experiment"] == gate._plan["id"], "wrong experiment or turn cap")
        # One state per branch. Serialize admission through completion so a concurrent
        # caller cannot mistake an in-flight or failed last request for a cutoff.
        with state.setdefault("_limit75_lock", Lock()):
            _check(not state.get("error") and not state.get("limit"), "closed branch")
            _check(0 <= state["decisions"] <= CAP, "invalid Solver count")
            if state["decisions"] == CAP:
                _check(state.get("_limit75_replied"), "unsettled final turn")
                # The last tool batch runs normally. No new calls, even compaction.
                raise gate.Limit("solver_turns")
            result = respond(job, audit, offline, state, q)
            if state["decisions"] == CAP:
                _check(q["role"] in ROLES and result is not None, "missing final reply")
                state["_limit75_replied"] = True
            return result

    @wraps(end_reason)
    def verified(meter, rc, elapsed, events, tools, offline):
        _check(0 <= meter["solver"] <= CAP, "Solver turn overrun")
        if meter["limit"] != "solver_turns":
            return end_reason(meter, rc, elapsed, events, tools, offline)
        _check(meter["solver"] == CAP and not meter["failed"] and not meter.get("error")
               and not meter["offline"] and not offline, "unproven Solver cutoff")
        _check(CAP <= meter["logical"] <= meter["physical"] <= 400
               and 0 <= tools <= 600, "turn cutoff metering mismatch")
        return "solver_turns"

    gate._respond = bounded
    host.end_reason = verified
    gate._limit75_handlers = (bounded, verified)
