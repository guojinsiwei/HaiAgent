"""Stream the minimum historical journal data for timing-replay.mjs to stdin.

Run read-only on the archive host. The stream contains private receipt text;
pipe it directly to Node. The resulting report contains aggregate counts and
hashes only. The task list was chosen by topic before evaluating any policy.
"""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
from runpy import run_path


BENIGN_TASKS = set("""
build-pov-ray hf-model-inference compile-compcert merge-diff-arc-agi-task
mteb-leaderboard mteb-retrieve git-multibranch pytorch-model-cli gpt2-codegolf
install-windows-3.11 regex-chess torch-pipeline-parallelism mcmc-sampling-stan
torch-tensor-parallelism modernize-scientific-stack train-fasttext
reshard-c4-data rstan-to-pystan schemelike-metacircular-eval
log-summary-date-ranges chess-best-move portfolio-optimization
circuit-fibsqrt fix-ocaml-gc large-scale-text-editing llm-inference-batching-scheduler
make-mips-interpreter path-tracing-reverse polyglot-rust-c query-optimize
""".split())
ADDITIONAL_TASKS = set("""
pytorch-model-recovery raman-fitting build-cython-ext largest-eigenval
tune-mjcf code-from-image regex-log sparql-university
""".split())
FIELD_NAMES = """
id key complete executed nativeToolError jobStage tool shellStageCoverage
pipelineNonzero category command exitCode stdout stderr reportedDiagnostic
runtimeProbe rawHashes callId before after clean checkStatus
executionStatus displayPartial
""".split()
ROUTE_FIELDS = FIELD_NAMES + [
    'arguments', 'observedTargets', 'dependenciesBefore', 'dependenciesAfter', 'shellStageReceipt',
]
EVENTS = set("""
outcome background_job_evidence semantic_route_action semantic_route_observation
semantic_replan_queued semantic_planner_started semantic_route_selected
semantic_route_switched semantic_planner_unavailable pre_step_context_update
""".split())
FROZEN_TREE = '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'


def read(file):
    return json.loads(file.read_bytes())


def emit(payload):
    encoded = gzip.compress(json.dumps(payload, separators=(',', ':')).encode())
    print(base64.b64encode(encoded).decode('ascii'), flush=True)


def stream(root, definitions_type=None):
    rows = read(root / 'health.json')['rows']
    protocol = read(root / 'protocol.json')
    lock = read(root / 'algorithm-source-lock.json')['arms']['hld-new']
    additional = root.name == 'tb2-gpt-delta-surf3-1207'
    eligible = ADDITIONAL_TASKS if additional else BENIGN_TASKS
    patch_name = 'gpt-overlay/gpt-delta.patch.yml' if additional else 'budget-overlay/hld-new/gpt-delta.patch.yml'
    patch = (root / patch_name).read_text()
    [window] = re.findall(r'^\s*semanticRouteWindow:\s*(\d+)\s*$', patch, re.MULTILINE)
    if protocol['source_trees']['hld-new'] != FROZEN_TREE:
        raise ValueError('Unexpected Delta tree for ' + root.name)
    trial_count = 0
    for row in rows:
        if row['arm'] != 'hld-new' or row['task'] not in eligible:
            continue
        if row['state'] != 'done' or row.get('engineering_clean') is not True:
            continue
        trial = Path(row['result']['trial'])
        live = trial / 'agent/live'
        result = read(trial / 'result.json')
        score = result['verifier_result']['rewards']['reward']
        proof = read(live / 'loaded-candidate.json')
        assert proof['loaded'] == {name: lock['sources'][name] for name in lock['modules']}
        assert proof['method'] == lock['method']
        assert result['task_name'] == row['task'] and not result['exception_info']
        assert score == row['result']['reward'] == float((trial / 'verifier/reward.txt').read_text())
        [journal] = (live / 'kz').glob('*.jsonl')
        digest = hashlib.sha256()
        records = []
        definitions = definitions_type() if definitions_type else None
        active = sent_definition = None
        with journal.open('rb') as lines:
            for line in lines:
                digest.update(line)
                entry = json.loads(line)
                if definitions is not None:
                    definitions.inspect_event(entry)
                if entry['event'] not in EVENTS:
                    continue
                item = {k: entry[k] for k in ('event', 'route_id', 'callId', 'originCallId',
                        'evidence_id', 'revision', 'to', 'active') if k in entry}
                if 'trigger' in entry:
                    item['kind'] = (entry['trigger'] or {}).get('kind')
                if definitions is not None:
                    if entry['event'] in ('semantic_route_selected', 'semantic_route_switched', 'semantic_planner_unavailable'):
                        active = entry.get('to') or entry.get('active')
                        sent_definition = None
                    definition = definitions.get(active)
                    if definition is not None and active != sent_definition:
                        item['routeDefinition'] = definition
                        sent_definition = active
                if isinstance(entry.get('evidence'), dict):
                    evidence = entry['evidence']
                    wanted = ROUTE_FIELDS if definitions is not None else FIELD_NAMES
                    item['evidence'] = {k: evidence[k] for k in wanted if k in evidence}
                records.append(item)
        payload = {'campaign': root.name, 'task': row['task'], 'trial': trial.name,
                   'split': 'additional_diagnostic' if additional else 'development_diagnostic',
                   'historicalRequestModel': protocol['model'],
                   'window': int(window), 'sha256': digest.hexdigest(),
                   'hasRouteDefinitions': definitions is not None, 'events': records}
        emit(payload)
        trial_count += 1
    return trial_count


if __name__ == '__main__':
    roots = sys.argv[1:]
    definitions_type = None
    if roots[:1] == ['--routes']:
        roots = roots[1:]
        definitions_type = globals().get('RouteDefinitions') or run_path(str(Path(__file__).with_name('route-audit-source.py')))['RouteDefinitions']
    if not roots:
        raise SystemExit('Specify frozen campaign directories')
    counts = {Path(path).name: stream(Path(path), definitions_type) for path in roots}
    emit({'completeCampaigns': counts})
