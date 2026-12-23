"""Keep rejected, fully billed Solver decisions inside the original branch budget."""
from functools import wraps
from pathlib import Path

# The broker has already discarded the entire tool batch on these outcomes.
_ERRORS = {
    "invalid tool": ({"tool_calls", "stop"}, "A tool name was unavailable."),
    "invalid_tool_json": ({"tool_calls"}, "Tool arguments were malformed JSON."),
    "invalid tool arguments": ({"tool_calls", "stop"}, "Tool arguments were not a JSON object."),
    "empty completion": ({"stop", "tool_calls"}, "The response was empty."),
    "output_limit": ({"length"}, "The response reached the per-message output limit."),
}


class _Rejected:
    """Private marker. Let the native broker check request hashes and log the error once."""
    def __init__(self, row):
        self.row = row


def _verify(g, row, job, q):
    # Empty completions and non-object arguments can fail in receive(), before
    # decode() normally verifies identity, sampling, reasoning and output length.
    kind = row["error"]
    route = g.client.route
    proof = row.get("route") or {}
    g.require(row.get("http") == 200 and row.get("posted") is True
              and row.get("event") == "error" and row.get("stream") is True
              and row.get("mode") == "sse" and row.get("done") is True
              and row.get("completion_id") and not row.get("reply_sha")
              and row.get("finish_reason") in _ERRORS[kind][0]
              and (kind != "invalid_tool_json" or row.get("tool_json_error")),
              "unconfirmed decision: " + kind)
    g.require(row.get("unknown") is False, "unknown usage")
    checked = row.copy()
    usage = g.client.account(checked)
    g.require(row.get("charge") == checked["charge"] and row.get("tokens") == checked["tokens"]
              and usage["completion_tokens"] <= q["max_tokens"] == row.get("max_tokens"),
              "decision accounting mismatch")
    temp = g.TEMPS[job["arm"]]
    echo = row.get("echo")
    rt = (row["usage"].get("completion_tokens_details") or {}).get("reasoning_tokens")
    if not (row.get("provider") == "DeepSeek" and row.get("group") == g.CFG["group"]
            and row.get("endpoint") == "https://" + route.HOST + g.client.CHAT
            and proof.get("peer") == route.PIN and proof.get("fallback") is False
            and len(proof.get("origins", [])) == 2
            and row.get("requested") == g.CFG["model"]
            and row.get("returned") in (g.CFG["model"], "deepseek-v4.1-flash-1214")
            and row.get("temperature") == temp
            and (echo is None or abs(float(echo) - temp) <= .0001)
            and row.get("thinking") == "disabled" and row.get("reasoning_bytes") == 0
            and (rt is None or (type(rt) is int and rt == 0))):
        g._halt("provider-mismatch", row)
        raise RuntimeError("invalid decision provenance")


def _feedback(row, tools, turn, consecutive):
    names = [t["function"]["name"] for t in tools]
    allowed = ("Available tools: " + ", ".join(names) + ". Use exact names and a complete "
               "JSON object per call." if names else "No tools are available.")
    reason = _ERRORS[row["error"]][1]
    if row.get("tool_json_error"):
        reason += " JSON error at character %d." % row["tool_json_error"]["offset"]
    return dict(role="user", content=(
        f"Decision {turn} was rejected ({consecutive} consecutive). {reason} "
        f"No tools from that response ran. {allowed} Choose the next action "
        "from the unchanged state or give a final answer if ready."))


def install():
    """Run after preflight installs limit200, before starting dispatcher threads."""
    import fork_gate as g
    g.require(Path(g.__file__).resolve().parent == Path(__file__).resolve().parents[1]
              and g.CAP == 200 and getattr(g, "_limit200_handlers", (None,))[0] is g._respond,
              "wrong experiment or turn cap")
    if getattr(g, "_feedback_handlers", None):
        g.require(g._feedback_handlers == (g._call, g._respond_one), "feedback handlers changed")
        return
    call, one = g._call, g._respond_one

    @wraps(call)
    def metered(directory, state, meta, msg):
        result, row = call(directory, state, meta, msg)
        if (state.get("_feedback_active") and result is None and row.get("error") in _ERRORS):
            # Bypass the legacy one-shot correction. The original error row and
            # all counters stay intact. The marker never crosses the DSH socket.
            return _Rejected(row), row
        return result, row

    @wraps(one)
    def decide(job, audit, offline, state, q):
        if offline or q["role"] not in g.SOLVER or job["phase"] not in ("formal", "canary"):
            return one(job, audit, offline, state, q)
        current = q
        consecutive = 0
        # limit200 serializes this whole block per branch. Each call to one()
        # rechecks the original deadline, tools, physical limit and logical id.
        state["_feedback_active"] = True
        try:
            while True:
                result = one(job, audit, offline, state, current)
                if not isinstance(result, _Rejected):
                    return result
                row = result.row
                _verify(g, row, job, current)
                turn = state["decisions"]
                consecutive += 1
                hint = _feedback(row, q["tools"], turn, consecutive)
                g.log(audit / "host-ledger.jsonl", dict(
                    event="decision_feedback", time=g.now(), from_uid=row["uid"],
                    reason=row["error"], turn=turn, consecutive=consecutive,
                    logical=current["number"], tools_executed=0, feedback=hint["content"]))
                if turn >= g.CAP:
                    raise g.Limit("solver_turns")
                g.require(not g.held(), "on hold")
                # Constant-size diagnostic; never feed malformed model output
                # back as instructions, or invent an assistant/tool exchange.
                current = dict(q, number=10**12 + turn, _cut_recovery=True,
                               messages=q["messages"] + [hint])
        finally:
            state.pop("_feedback_active", None)

    g._call, g._respond_one = g._feedback_handlers = (metered, decide)
