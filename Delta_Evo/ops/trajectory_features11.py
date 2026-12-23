"""Training journal -> anonymous local decisions. Never copy any journal text.

The caller supplies the split manifest and attaches a verified official score.
Window progress below is only an observed local check, never the training reward.
Each context occurrence is counted once; windows for adjacent anchors may overlap.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re


_READ = ('read', 'grep', 'glob')
_MISS = re.compile(r'^(?:no (?:matches|files)|found 0)\b', re.I)
_TEST = re.compile(r'(?:^|[\s;&|])(?:pytest|py\.test|unittest|python[\d.]* -m (?:pytest|unittest))\b')
_PASS = re.compile(r'\b[1-9]\d* passed\b|^OK(?:\s|$)', re.M)
_FAIL = re.compile(r'\b[1-9]\d* (?:failed|errors?)\b|^FAILED\b', re.M)
_COUNTS = ('tools failures repeats misses read_stalls stalls edits checks passes switches '
           'evo_started evo_switched evo_kept evo_skipped evo_followed evo_progress '
           'monitor_stalls monitor_progress review_veto memory_recall incomplete').split()
_OPS = ('recall','decompose','challenge','propose','compare','choose','switch')
_FLAGS = ('repeat','miss','failure','stalled','after_edit','rival','memory')


def _step(r, tail):
    tool = r.get('tool')
    text = str(r.get('stdout') or '')
    miss = bool(r.get('noMatch') or (tool in ('grep','glob') and _MISS.match(text.lstrip())))
    code = r.get('exitCode')
    failed = bool(r.get('timedOut') or r.get('nativeToolError') or r.get('aborted')
                  or r.get('checkStatus') == 'public_check_failed'
                  or (not miss and (r.get('failureObserved') or code not in (None, 0))))
    edited = (str(r.get('before')).startswith('sha256:') and
              str(r.get('after')).startswith('sha256:') and r['before'] != r['after'])
    repeated = bool(r.get('repeatedObservationOf') or (r.get('repeatedObservationCount') or 0)>1
                    or ((r.get('identicalReceipt') or {}).get('count') or 0)>1
                    or (r.get('key') and any(r['key']==q[0] and r.get('after')==q[1] for q in tail)))
    test = tool=='bash' and (r.get('category')=='test' or bool(_TEST.search(str(r.get('command') or ''))))
    checked = test or r.get('checkStatus') in ('public_check_passed','public_check_failed')
    passed = bool(r.get('complete') and not failed and not miss and (
        r.get('taskSuccess') is True or r.get('checkStatus')=='public_check_passed'
        or (test and code==0 and _PASS.search(text) and not _FAIL.search(text))))
    read = tool in _READ and bool(r.get('complete')) and not (edited or passed or r.get('nativeToolError'))
    flags = {name for name, value in (
        ('failure',failed), ('repeat',repeated), ('miss',miss), ('after_edit',edited),
        ('read_stall',read and len(tail)==4 and all(q[2] for q in tail))) if value}
    if 'read_stall' in flags or sum(q[3] for q in tail)+failed >= 2:
        flags.add('stalled')
    action = ('check' if checked else 'read' if tool=='read' else 'search' if tool in ('glob','grep')
              else 'edit' if tool in ('edit','write','apply_patch') else 'shell' if tool=='bash' else 'other')
    token = action + ''.join(mark for mark,on in (
        ('+',passed),('!',failed),('?',miss),('=',repeated),('*',edited)) if on)
    tail.append((r.get('key'),r.get('after'),read,failed))
    del tail[:-4]
    return dict(flags=flags, action=token, passed=passed, checked=checked, read=read,
                route=r.get('semanticRoute'))


def _prefix(path,job):
    """Return the first independent journal line, never guess from a tool count."""
    proof = path.parent.parent/'prefix-proof.json'
    child = job.get('arm')=='child' or bool(job.get('prefix_requests'))
    if path.parent.name!='kz' or not proof.is_file():
        return ('unmatched' if child else 'none'),0
    try:
        p = json.loads(proof.read_bytes())
        first = p['first_paid_logical']
        if (p.get('verified') is not True or type(first) is not int or first<1
                or job.get('arm','child')!='child' or p.get('arm','child')!='child'
                or job.get('prefix_requests',first-1)!=first-1
                or any(p[k]!=job[k] for k in ('task','experiment') if k in p and k in job)):
            return 'unmatched',0
        # R9 first replays an opening tape and then a tail. logical_count
        # describes only the opening, so align on the complete admission sequence.
        n = 0
        decision = None
        with path.open('rb') as src:
            for line_no,line in enumerate(src):
                if not line.strip():
                    continue
                e = json.loads(line)
                event = e.get('event')
                if event=='request_admitted':
                    n += 1
                    actual = e['usage']['requests']
                    if type(actual) is not int or actual!=n:
                        break
                    if n==first:
                        return 'verified',decision if decision is not None else line_no
                elif n==first-1:
                    # The branch choice precedes the request it causes. Preserve
                    # that choice only after the final replayed tool has run.
                    if event=='outcome':
                        decision = None
                    elif event in ('fork9_ready','train_decision','r7_decision') and decision is None:
                        decision = line_no
    except (KeyError,ValueError,TypeError,AttributeError,OSError):
        pass
    return 'unmatched',0


def summarize_trace(path):
    """One training kz/*.jsonl. Space is proportional to actions, not transcript size."""
    path = Path(path)
    job = {}
    if path.parent.name=='kz':
        audit = path.parent.parent
        for folder in (audit, audit.parent):
            meta = folder/'job.json'
            if meta.is_file():
                current = json.loads(meta.read_bytes())
                if current.get('split') not in ('train',None):
                    raise ValueError('non-training journal')
                job = job or current
    prefix_state,start = _prefix(path,job)
    out = Counter(dict.fromkeys(_COUNTS,0))
    out['prefix_tools'] = 0
    rows, anchors, actions = [], {}, {}
    tails = defaultdict(list)
    fork_route = None
    with path.open('rb') as file:
        for line_no,line in enumerate(file):
            if not line.strip():
                continue
            e = json.loads(line)
            event = e.get('event')
            if event=='outcome':
                r = e.get('evidence') or {}
                if (r.get('executed') is not True or r.get('jobStage') not in (None,'final')
                        or str(r.get('callId')).startswith(('kz-critic-','kz-rollback-'))):
                    continue
                row = _step(r,tails[r.get('semanticRoute')])
                if r.get('id'):
                    anchors[r['id']] = len(rows)
                rows.append(row)
                if line_no<start:
                    out['prefix_tools'] += 1
                    continue
                out['tools'] += 1
                for name,flag in (('failures','failure'),('repeats','repeat'),('misses','miss'),
                                  ('edits','after_edit'),('read_stalls','read_stall'),('stalls','stalled')):
                    out[name] += int(flag in row['flags'])
                out['checks'] += int(row['checked'])
                out['passes'] += int(row['passed'])
                out['incomplete'] += int(r.get('complete') is False)
                continue
            if line_no<start:
                continue
            if event=='semantic_route_switched':
                out['switches'] += 1
            elif event=='evo_started':
                out['evo_started'] += 1
            elif event=='evo_operation' and e.get('op') in _OPS:
                out['op_'+e['op']] += 1
                out['memory_recall'] += int(e['op']=='recall')
            elif event in ('r5_selection','r5_executed','r52_probe','r52_next_action',
                           'r7_decision','r7_delivered','r7_observed','r7_route_decision',
                           'fork9_ready','fork9_selected','semantic_plan_failed','budget_exhausted'):
                out[event] += 1
                if event=='fork9_ready':
                    fork_route = (e.get('view') or {}).get('active')
            elif event=='monitor_review':
                verdict = (e.get('review') or {}).get('verdict')
                if verdict=='stalled':
                    out['monitor_stalls'] += 1
                    if rows:
                        rows[-1]['flags'].add('monitor_stall')
                if verdict=='progress':
                    out['monitor_progress'] += 1
            if event not in ('semantic_route_switched','evo_committed','evo_skipped','fork9_selected'):
                continue
            i = anchors.get(e.get('anchor'),len(rows)-1)
            if i<0:
                continue
            target = e.get('to')
            prior = e.get('from') or (fork_route if event=='fork9_selected' else rows[i]['route'])
            change = bool(prior and target and prior!=target)
            length = 6
            if event=='evo_committed':
                choice = 'evo_switch' if change else 'evo_keep'
                out['evo_switched' if change else 'evo_kept'] += 1
                if e.get('length') in (2,4,6):
                    length = e['length']
            elif event=='evo_skipped':
                choice = 'evo_skip'
                out['evo_skipped'] += 1
                out['review_veto'] += int(e.get('reason')=='comparison_veto')
            elif event=='fork9_selected':
                choice = 'fork_switch' if change else 'fork_keep'
            else:
                choice = 'switch'
            # A native switch and its delayed evo/fork commit can share a boundary.
            # Native notices never overwrite a more specific recorded decision.
            if choice!='switch' or i not in actions:
                actions[i] = (choice,target,length)
            if choice=='switch' or change:
                rows[i]['flags'].add('switch')
            if event.startswith('evo_'):
                signals = e.get('signals') or ()
                rows[i]['flags'].update(v for v in _FLAGS if v in signals and
                    not (v=='failure' and 'miss' in rows[i]['flags']))

    contexts = defaultdict(Counter)
    examples = {}
    for i,row in enumerate(rows):
        shared = i<out['prefix_tools']
        if shared and i not in actions:
            continue
        decision,target,length = actions.get(i,('continue',None,6))
        flags = row['flags']
        if decision!='continue':
            flags.add(decision)
        if not flags:
            continue
        follow = []
        begin = max(i+1,out['prefix_tools'])
        for later in rows[begin:begin+length]:
            if target and target!=later['route']:
                break
            follow.append(later)
        progress = int(any(q['passed'] for q in follow))
        if decision in ('evo_switch','evo_keep'):
            out['evo_followed'] += int(bool(follow))
            out['evo_progress'] += progress
        metrics = dict(n=1,followed=int(bool(follow)),progress=progress,
                       checked=int(any(q['checked'] for q in follow)),
                       failed=int(any('failure' in q['flags'] for q in follow)),
                       repeated=int(any('repeat' in q['flags'] for q in follow)),
                       edited=int(any('after_edit' in q['flags'] for q in follow)),
                       read_only=int(bool(follow) and all(q['read'] for q in follow)),
                       switched=int('switch' in flags))
        # A new decision may point at the last common receipt. Keep that
        # receipt visible in examples without counting its failure twice.
        for flag in (flags & {decision,'switch'} if shared else flags):
            contexts[flag].update(metrics)
        category = decision if decision!='continue' else next(
            (k for k in ('monitor_stall','repeat','miss','failure','read_stall','stalled') if k in flags),None)
        if not category:
            continue
        rank = (bool(follow),progress,metrics['checked'],metrics['failed'],len(follow))
        if category not in examples or rank>examples[category][0]:
            examples[category] = (rank,dict(context=sorted(flags),decision=decision,
                before=[q['action'] for q in rows[max(0,i-3):i+1]],
                after=[q['action'] for q in follow],progress=progress))
    order = ('evo_switch','evo_keep','evo_skip','fork_switch','fork_keep','switch',
             'monitor_stall','repeat','miss','failure','read_stall','stalled')
    out = dict(out)
    out['prefix_state'] = prefix_state
    out['contexts'] = {k:dict(contexts[k]) for k in sorted(contexts)}
    out['examples'] = [examples[k][1] for k in order if k in examples][:4]
    return out
