"""Read-only, score-blind paired selector replay. From the experiment root:
DELTA_NODE=/path/to/node python3 -B - < replay.py
Only the two pinned selector modules execute. No historical tools are run.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


ROOT = Path("/EXAMPLE_WORKSPACE/motivation-classics-20261220")
OLD = "7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8"
ALLOW = "d139d62af73b6bf3c24faadeb0ead1341cb5ce116fe1525b27ee8a90825c3f0a"
# Attempt indices alone, taken from maintenance/at100/snapshot.json.gz.
RETRIED = {
    ("beec04b166a8ab0d", 3),
    ("04f845c602a56c66f5ae7eb2a77857920508f0cda24777b8af68403e6cea65a8", 4),
    ("3e3aa040a9c294637eaffb7ddfc4b4c9f82fea7267117e47a1d038d3e1735aee", 4),
}
EVENT = re.compile(br'"event"\s*:\s*"([a-z_]+)"')


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(file):
    check(file.resolve() == file, "unexpected link")
    return json.loads(file.read_bytes())


def first_plan(lines):
    output = draw = accepted = None
    omit = set()
    calls = 0
    for line in lines:
        match = EVENT.search(line, 0, 512)
        if not match:
            continue
        name = match.group(1)
        if name == b"semantic_planner_started":
            if draw:
                break
            calls += 1
            output = None
        elif name == b"role_response" and not draw:
            event = json.loads(line)
            if event["role"] == "semantic_planner":
                output = event["output"]
        elif name == b"semantic_initial_selection":
            draw = json.loads(line)
        elif name == b"semantic_route_selected" and not accepted:
            accepted = json.loads(line)
        elif name == b"semantic_secondary_proposal_omitted" and accepted:
            x = json.loads(line)
            omit.update(x.get("indices", [x.get("index")]))
        elif accepted and name in (b"semantic_route_action", b"pre_step_context_update"):
            break
    if not draw and not accepted:
        return None
    check(draw and accepted and output and accepted["revision"] == 1
          and accepted["to"] == draw["selected"], "inconsistent initial plan")
    # Same JSON envelope accepted by parseRoleOutput. Keep only the fields
    # used by chooseInitial. No commands are passed as executable arguments.
    raw = json.JSONDecoder().raw_decode(output, output.index("{"))[0]["new_routes"]
    routes = [v for i,v in enumerate(raw, 1) if i not in omit]
    ids = accepted["proposed_ids"]
    evaluations = {x["route_id"]: x for x in accepted["evaluations"]}
    check(len(routes) == len(ids) == len(evaluations), "proposal alignment")
    eligible = []
    for rid, r in zip(ids, routes):
        ev = evaluations[rid]
        if ev["disposition"] == "retain" and ev.get("assessment_source") != "carried_history":
            eligible.append(dict(id=rid, target=r["target"], mechanism=r["mechanism"],
                                 steps=[r["steps"][0]], evaluation={"suitability":ev["suitability"]}))
    keys = ("algorithm","seedHash","draw","recommended","selected","options")
    return dict(eligible=eligible, receipt={k:draw[k] for k in keys}, delayed=calls > 1)


NODE = r"""
import {readFileSync} from 'node:fs';
import {isDeepStrictEqual as equal} from 'node:util';
const {modules, rows}=JSON.parse(readFileSync(0,'utf8'));
const [{chooseInitial:old},{chooseInitial:next}]=await Promise.all(modules.map(url=>import(url)));
const counts={replayed:0,old_verified:0,delayed:0,old_multiple:0,new_multiple:0,
  old_alternative:0,new_alternative:0,expanded_shortlist:0,changed:0,
  chosen_newly_eligible:0,changed_first_step:0,changed_target:0,changed_points:0,
  old_options:{},new_options:{},new_excluded:{}};
const changed=new Set();
const norm=s=>s.toLowerCase().replace(/[^\p{L}\p{N}_./]+/gu,' ').trim();
const add=(d,k)=>d[k]=(d[k]||0)+1;
for(const {point,eligible,seed,receipt,delayed} of rows) {
  const best=eligible.reduce((a,b)=>b.evaluation.suitability>a.evaluation.suitability?b:a);
  const a=old(best,eligible,seed), b=next(best,eligible,seed);
  if(!equal(a.audit,receipt)||a.audit.draw!==b.audit.draw||a.audit.seedHash!==b.audit.seedHash)
    throw Error("old selector audit or common draw mismatch");
  counts.replayed++; counts.old_verified++; counts.delayed+=Number(delayed);
  for(const [label,run] of [['old',a],['new',b]]) {
    const n=run.audit.options.length;
    add(counts[label+'_options'],n);
    counts[label+'_multiple']+=Number(n>1);
    counts[label+'_alternative']+=Number(run.selected.id!==best.id);
  }
  for(const x of b.audit.excluded||[])add(counts.new_excluded,x.reason);
  counts.expanded_shortlist+=Number(b.audit.options.length>a.audit.options.length);
  if(a.selected.id!==b.selected.id) {
    changed.add(point); counts.changed++;
    counts.chosen_newly_eligible+=Number(!a.audit.options.some(x=>x.id===b.selected.id));
    counts.changed_first_step+=Number(norm(a.selected.steps[0])!==norm(b.selected.steps[0]));
    counts.changed_target+=Number(norm(a.selected.target)!==norm(b.selected.target));
  }
}
counts.changed_points=changed.size;
process.stdout.write(JSON.stringify(counts));
"""


def main():
    check(Path.cwd() == ROOT, "wrong experiment root")
    ctrls = [ROOT / (tag + "-controller-20261227") for tag in ("v4d","v4d2")]
    files = [d / "src/fork-routing.mjs" for d in ctrls]
    digests = [sha(f.read_bytes()) for f in files]
    check(all(f.resolve() == f for f in files) and digests == [
        "b2247ab0ea45449ba801e5b432663ef8b1c646c5ef7d140eb80eb19e89832758",
        "8ac9339f7363d93586ba1df36382c654433e33b8bae9cc7822470dd5ad398244"],
        "selector source changed")
    allow = ctrls[1] / "allowlist.json"
    check(sha(allow.read_bytes()) == ALLOW, "changed cohort")
    slots = {(r["point"], r["repeat"]) for r in read(allow)}
    check(len(slots) == 100 and RETRIED <= slots, "invalid cohort")
    rows = []
    for pid, n in sorted(slots):
        name = "attempt-02" if (pid,n) in RETRIED else "attempt-01"
        dirs = list(ROOT.glob("v4d-*-20261227/runs/%s/%d/delta_v4/%s" % (pid,n,name)))
        check(len(dirs) == 1 and dirs[0].resolve() == dirs[0], "missing or duplicate attempt")
        d = dirs[0]
        job = read(d / "job.json")
        device = d / "audit/device"
        ident = read(device / "identity.json")
        seed = ident["config"]["branchSeed"]
        check(ident["source"] == OLD and ident["point"] == pid and job["repeat"] == n
              and seed == sha(job["id"].encode()), "branch identity mismatch")
        logs = list((device / "kz").glob("*.jsonl"))
        check(len(logs) == 1 and logs[0].resolve() == logs[0], "missing or duplicate KZ log")
        with logs[0].open("rb") as stream:
            record = first_plan(stream)
        if record:
            rows.append(dict(record, seed=seed, point=pid))
    body = dict(modules=[f.as_uri() for f in files],rows=rows)
    proc = subprocess.run([os.environ.get("DELTA_NODE","node"), "--input-type=module", "-e", NODE],
                          input=json.dumps(body).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=60)
    check(proc.returncode == 0, "selector invocation or replay verification failed")
    summary = json.loads(proc.stdout)
    check(summary["old_verified"] == len(rows), "partial verification")
    print(json.dumps(dict(summary, slots=len(slots), no_accepted_plan=len(slots)-len(rows),
                          selectors=digests), sort_keys=True))


if __name__ == "__main__":
    main()
