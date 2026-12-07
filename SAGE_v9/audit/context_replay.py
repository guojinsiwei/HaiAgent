"""Summarize the read-only paired v8/v9 role-context projection on WZ7 v8 trace prefixes."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run

src = HERE.parent / "src/sage9"
sources = {name:(src/name).read_text(encoding="utf-8") for name in ("context.py", "memory.py", "runtime.py")}
for name in ("context.py", "memory.py"):
    sources["v8/"+name] = (WORK/"SAGE_v8/src/sage8"/name).read_text(encoding="utf-8")
program = HERE / "context_replay_remote.py"
rows = json.loads(run(program.read_text(encoding="utf-8"), json.dumps(sources), timeout=160))
def read(p): return json.loads((WORK / p).read_bytes())
v4 = {r["task_id"]: r["v4_effective_score"] for r in read("SAGE_v7/audit/historical-pairing.json")["rows"]}
v8 = {r["task"]: r["score"] for r in read("SAGE_v8/runs/wz7-frozen66-20261206/final-results.json")["rows"]}
assert len(rows)==len(v4)==len(v8)==66 and {r["task"] for r in rows}==v4.keys()==v8.keys()
counts = defaultdict(Counter)
for row in rows:
    tid = row["task"]
    group = ("both_full" if v4[tid]==1 else "v8_only") if v8[tid]==1 else (
        "v4_only" if v4[tid]==1 else "neither_full")
    for key in (group, "all"):
        for name, value in row["counts"].items():
            if name.endswith("_max_bytes"):
                counts[key][name] = max(counts[key][name], value)
            else:
                counts[key][name] += value
        counts[key]["tasks"] += 1
result = dict(scope="All 66 selected v8 attempts, only Planner/Solver requests, same chronological inputs and replies. "
                    "The comparison uses the logged v8 state and the v9 Episode.role_state method including remaining_gui_actions "
                    "from each original episode's max_actions. Each observation PNG is read on WZ7, SHA-256 verified and "
                    "used for ordinary memory archive admission. v8_packet_reproduced counts exact structural matches of the "
                    "reconstructed v8 role packet with the logged one. *_state_utf8 counts compact UTF-8 JSON bytes, and "
                    "*_client_state_text_utf8 uses the client's json.dumps(state, ensure_ascii=False) with default separators. "
                    "Both exclude system messages, other wrapper fields, and image bytes. They do not measure billed tokens, "
                    "extra hypothetical format retries, new trajectories, or success rates.",
              hash_sources={**{n:sha256(c.encode()).hexdigest() for n,c in sources.items()},
                            program.name:sha256(program.read_bytes()).hexdigest()},
              groups=counts, rows=rows)
(HERE/"context_replay.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
print(json.dumps(counts,indent=2))
