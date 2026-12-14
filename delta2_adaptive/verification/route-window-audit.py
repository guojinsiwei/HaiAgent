"""Read frozen historical trials in prefix or outcome mode. See route-window-audit.md."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def public_summary(r):
    """Whitelist short diagnostic and measurement tokens. Never export the command or free-form output."""
    output = (r.get("stdout") or "") + "\n" + (r.get("stderr") or "")
    vocabulary = re.compile(r"\b(?:accuracy|precision|recall|score|validation|P@1|R@1|bytes|errors?|failed|passed|success|correct|expected|actual|matched|mismatch|different|identical|verified|installed|version|compil(?:ed|ation)|built|undefined|exception|not found|No such file|similarity|PSNR|SSIM|RMSE|MAE|matches|rows|columns|dimensions|checksum|skipped|converged|divergences|draws|posterior|sampling|loading|loaded|ran|tests?|F1|seconds|iterations|count|exists|runtime|timeout|rejected|accepted|maximum|minimum|produced|output|model.bin|warning|completed|successfully)\b",re.I)
    metric = re.compile(r"\b(?:P@1|R@1|accuracy|precision|recall|score|bytes|similarity|MAE|RMSE|PSNR|SSIM|mismatch(?:es)?|iterations|errors?|passed|failed|rows|columns|draws|F1|seconds)\s{0,6}(?:[:=]\s*)?\d+(?:\.\d+)?%?|\b\d+ (?:failed|passed|errors?|bytes|mismatches)\b",re.I)
    names = list(dict.fromkeys(s.lower() for s in vocabulary.findall(output)))[:14]
    measurements = list(dict.fromkeys(" ".join(s.split()) for s in metric.findall(output)))[:12]
    keyed=re.compile(r"""(?i)(?<![a-z0-9_/])["']?([a-z][a-z0-9_]{1,27})["']?\s*(?:=|:)\s*(true|false|nan|inf|-?\d+(?:\.\d+)?(?:e[-+]?\d+)?)(?![a-z0-9_.])""")
    safe_keys=re.compile(r"(?i)^(?:(?:max|min|abs|rel|mean|median|n|num|total|target|reference|ref|actual|validation|valid|train|best|baseline|time|speed|state|full|test|public|exact|pixel|sample|retained|draw|file|new|old|output|score|candidate|native|runtime|wall|is|has)[_a-z0-9]*|acc|ok|pass|passed|failed|difference|diff|error|ratio|size|version|equal|correct|count|bytes|mse|mismatch|ssim)$")
    pairs=list(dict.fromkeys(k+"="+v for k,v in keyed.findall(output) if safe_keys.fullmatch(k)))[:18]
    defects=list(dict.fromkeys(re.findall(r"\b(?:ImportError|ModuleNotFoundError|OSError|FileNotFoundError|AssertionError|ValueError|AttributeError|TypeError|TimeoutError|command not found|No such file or directory|not installed|not supported|permission denied|Connection refused|Could not find a version|no matching distribution|HTTP Error [45]\d\d|segmentation fault|build failed|compile error)\b",output,re.I)))[:8]
    key=(r.get('tool'),r.get('key'),r.get('exitCode'),r.get('stdout'),r.get('stderr'),r.get('before'),r.get('after'))
    stable=bool(r.get('before') and r['before'].startswith('sha256:') and r['before']==r.get('after'))
    signature=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24] if stable and r.get('key') else None
    return {"id":r["id"], "tool":r["tool"],"category":r.get("category"),"complete":r.get("complete"), "signature":signature,
            "executed":r.get("executed"),"status":r.get("exitCode"),"stage":r.get("shellStageCoverage"),
            "terms":names,"metrics":measurements,"fields":pairs,"diagnostics":defects}


def inspect(trial, expected, scored):
    kz = trial / 'agent/live/kz'
    [journal] = kz.glob('*.jsonl')
    assert hashlib.sha256(journal.read_bytes()).hexdigest() == expected['sha256']
    if scored:
        result = json.loads((trial/'result.json').read_bytes())
        reward = float((trial/'verifier/reward.txt').read_text())
        assert reward == result["verifier_result"]["rewards"]["reward"] and reward in (0,1)
    defs, receipts, bindings = RouteDefinitions(), {}, {}
    active, revision, rows, actions, pending = None, 0, [], 0, None
    windows, monitors, review_outcomes = [], [], {}
    for line in journal.open():
        e = json.loads(line)
        kind = e['event']
        defs.inspect_event(e)
        if kind in ('semantic_route_selected','semantic_route_switched','semantic_planner_unavailable'):
            if pending == 'route_window' and scored and windows and windows[-1]['kind']=='periodic':
                review_outcomes[windows[-1]['key']]=('unavailable' if kind.endswith('unavailable') else ('switch' if kind.endswith('switched') else 'retain'))
            revision = e.get('revision', revision)
            active = e.get('to',e.get('active'))
            rows, actions, bindings, pending, monitors = [], 0, {}, None, []
        if kind in ('outcome','background_job_evidence') and e.get('evidence'):
            r=e['evidence']; receipts[r['id']] = r
        if kind == 'semantic_route_action' and e['route_id'] == active:
            bindings[e['callId']] = revision
            actions += 1
        if kind == 'monitor_review' and scored:
            monitors.append(e.get('review',{}).get('verdict'))
        if kind == 'semantic_route_observation' and e['route_id']==active:
            r=receipts[e['evidence_id']]
            if bindings.get(r['callId']) == revision and (not r.get('jobStage') or r.get('jobStage')=='final'):
                bindings.pop(r['callId'])
                rows.append(r)
        trigger=e['trigger'].get('kind') if isinstance(e.get('trigger'),dict) else None
        periodic = kind=='semantic_replan_queued' and trigger=='route_window' and not pending
        extra = (expected['task']=='circuit-fibsqrt' and revision==1 and actions==4 and kind=='pre_step_context_update' and not pending
                 and not any(w['kind']=='early-example' for w in windows))
        if periodic or extra:
            key=f"{expected['task']}/{revision}/{actions}"
            w={'key':key,'kind':'periodic' if periodic else 'early-example','route':active}
            if not scored:
                w.update(definition=defs.get(active),observations=[public_summary(r) for r in rows])
            else:
                w.update(score=int(reward),priorMonitors=dict(Counter(monitors)))
            windows.append(w)
        if kind=='semantic_replan_queued':
            pending=trigger
        if kind=='semantic_planner_started':
            pending=trigger
    if scored:
        for w in windows:
            w['laterNativeReview']=review_outcomes.get(w['key'])
    assert sum(w['kind']=='periodic' for w in windows) == expected['windows'], expected['task']
    return windows


def export(roster, scored=False, archive=Path('/mnt/data3/surf3')):
    windows=[]
    for group in sorted(set(t['campaign'] for t in roster)):
        root=archive/group
        rows=json.loads((root/'health.json').read_bytes())['rows']
        for t in (x for x in roster if x['campaign']==group):
            [row]=[r for r in rows if r['arm']=='hld-new' and r['task']==t['task'] and Path(r.get('result',{}).get('trial','')).name==t['trial']]
            windows.extend(inspect(Path(row['result']['trial']),t,scored))
    return windows


def roster_from_reports(paths):
    return [{**{k:t[k] for k in ('task','sha256','trial','campaign')},
             'windows':t['results']['5']['matchedReviews']}
            for p in paths for t in json.loads(Path(p).read_text(encoding='utf-8-sig'))['tasks']]


def summarize(prefixes, outcomes, judgments):
    blind=json.loads(prefixes.read_text(encoding='utf-8-sig'))
    revealed={r['key']:r for r in json.loads(outcomes.read_text(encoding='utf-8-sig'))}
    decisions=json.loads(judgments.read_text(encoding='utf-8'))
    assert all('score' not in r and 'priorMonitors' not in r for r in blind)
    assert len(blind)==len(revealed)==61 and {w['key'] for w in blind}==set(revealed)
    assert all(k in revealed for k in decisions['labels'])
    report=[]
    for w in blind:
        key=w['key']
        assert w['definition'] and all(w['definition'].values())
        label,ids,note=decisions['labels'].get(key,[decisions['default'],[],None])
        assert set(ids)<=set(r['id'] for r in w['observations'])
        report.append({'key':key,'kind':w['kind'],'route':w['route'],
                       'routeConditionHash':hashlib.sha256(json.dumps(w['definition'],sort_keys=True).encode()).hexdigest(),
                       'observations':len(w['observations']),'assessment':label,'citedEvidence':ids,'basis':note,
                       **{k:revealed[key][k] for k in ('score','priorMonitors','laterNativeReview')}})
    periodic=[w for w in report if w['kind']=='periodic']
    return {'schema':1,'method':decisions['method'],'sourceTasks':34,'periodicTasks':len({w['key'].split('/')[0] for w in periodic}),
            'periodicWindows':len(periodic),'prefixFileSha256':hashlib.sha256(prefixes.read_bytes()).hexdigest(),
            'frozenJudgmentsSha256':hashlib.sha256(judgments.read_bytes()).hexdigest(),
            'blindAssessment':dict(Counter(w['assessment'] for w in periodic)),
            'subsequentNativePlannerDecisions':dict(Counter(w['laterNativeReview'] for w in periodic)),'windows':report}


if __name__=='__main__':
    import sys
    from importlib.util import module_from_spec,spec_from_file_location
    op=sys.argv[1]
    if op=='summarize':
        print(json.dumps(summarize(*map(Path,sys.argv[2:])),indent=2))
    elif op in ('prefixes','outcomes'):
        spec=spec_from_file_location('route_defs',Path(__file__).with_name('route-audit-source.py'))
        module=module_from_spec(spec);spec.loader.exec_module(module);RouteDefinitions=module.RouteDefinitions
        print(json.dumps(export(roster_from_reports(sys.argv[3:]),op=='outcomes',Path(sys.argv[2]))))
    else:
        raise SystemExit('Use prefixes|outcomes ARCHIVE REPLAY_JSON ... or summarize PREFIX_JSON OUTCOME_JSON JUDGMENTS_JSON')
