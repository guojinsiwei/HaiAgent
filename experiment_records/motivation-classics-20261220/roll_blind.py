"""Offline audit. No networking, no model calls, no shell execution. All source traces stay on the host."""
import json, re, time, sys, os, hashlib, itertools
from collections import Counter
from pathlib import Path
from statistics import mean
from roll_compare import summarize
from roll_report import read, records
OUT=Path(__file__).resolve().parent/'rollout-16k-20261222'
# Coarse direction proxies derived from public symptoms and archived direction dictionaries.
# The key is local to an issue. These labels are triage hints, not final semantic annotations.
CUES={
'2905': [('value unwrapping',r'HasValues|as_compatible_data|getattr\(.*values|\.values\b'),('array conversion',r'__array__|array_function|asarray|dataarray.py'),('indexed assignment',r'__setitem__|\.loc\[|indexing.py')],
'3677': [('input normalization',r'coerce_pandas|merge_core|\.items\(|merge.py'),('dataset method',r'merge\(|dataset.py|DataArray')],
'4094': [('index layout',r'indexes|MultiIndex|stacked\.coords|\.dims'),('unstacking',r'to_unstacked|unstack\(|\.merge\(|dataset.py')],
'6599': [('time offset',r'offset|subtract|NaT'),('time conversion',r'datetime_to_numeric|timedelta|datetime64|_ensure_numeric'),('polynomial',r'polyval|test_computation')],
'7229': [('attribute merge',r'combine_attrs|merge_attrs|merge.py'),('coordinate metadata',r'coord.*attrs|\.attrs\b'),('wrapper',r'apply_ufunc|keep_attrs|computation.py')],
'4661': [('path precedence',r'PYLINTHOME|PYLINT_HOME|pylint_home'),('directory policy',r'XDG|platformdirs|appdirs')],
'4970': [('actual warning',r'R0801|python.*-m pylint'),('threshold',r'min[-_]similarity|min_lines'),('matching',r'hash_line|common|similar.py')],
'6528': [('path exclusion',r'ignore_paths|ignore-pattern|_is_ignored|ignore-paths'),('recursive discovery',r'discover|recursive|expand_modules|walk\(')],
'10081':[('skip propagation',r'__unittest_skip|skipif|\.skip'),('teardown',r'teardown|--pdb|unittest.py')],
'5840': [('case normalization',r'lower\(|normcase|realpath|resolve\('),('module search',r'conftest|sys.path|import_path|pyimport')],
'6197': [('package initialization',r'__init__\.py|foobar|import_path'),('collection',r'collect|Package|python.py')],
'7490': [('xfail evaluation',r'xfailed_key|evaluate_xfail|makereport|skipping.py'),('dynamic mark',r'add_marker|iter_markers|mark/structures'),('expected failure',r'xfail|xpass')],
'20438':[('product representation',r'ProductSet|FiniteSet|productset'),('subset comparison',r'is_subset|issubset|_eval_is|sets.py'),('symbolic equality',r'relational|equals\(')],
'12481':[('composition',r'Cycle\(|__mul__|_af_rmul|multiply'),('construction',r'Permutation|__new__|disjoint|permutations.py')]}
def cue(task,cmd):
    if re.search(r'\bgit\s+(?:log|show|blame|bisect)\b',cmd):return 'revision history'
    return next((k for k,r in CUES[task.rsplit('-',1)[-1]] if re.search(r,cmd,re.I)),None)
def classify(point,folder):
    seed='sha256:'+point['patch']
    route=None;changed=False;tested=False; evidence=[]; unavailable=0
    for e in records(folder/'events.jsonl',Counter()):
        if e.get('type')!='tool' or e['index']>=10:continue
        cmd,out=e['command'],e['output']
        edit=seed!=e['scope'];seed=e['scope']
        failed=e['returncode'] in (124,125,126,127,137) or bool(re.search(r'No such file or directory|command not found|no tests ran|No matching distribution found',out,re.I))
        if failed:unavailable+=1
        # An actual execution of a test suite after a workspace change, with counts. Not an inference of correctness.
        counts=re.findall(r'\b\d+ (?:passed|failed|errors?)\b',out[-1700:])
        test=bool((changed or edit) and not failed and counts and re.search(r'\b(pytest|py\.test|unittest)\b',cmd))
        label=None if edit or failed or not out.strip() or 'SUBMIT_FINAL_OUTPUT' in cmd else cue(point['task'],cmd)
        if label and not route:route=label
        if edit:changed=True
        tested|=test
        evidence.append(dict(i=e['index'],editing=edit,topic=label,test_counts=counts if test else [],
                             command_sha=hashlib.sha256(cmd.encode()).hexdigest(),output_sha=hashlib.sha256(out.encode()).hexdigest()))
    return dict(route=route,changed=changed,test_after_change=tested,unavailable=unavailable,actions=evidence)
def audit(root):
    plan=read(root/'design.json')
    summaries=[];rows=[];mix=Counter()
    for point in plan['points']:
        for rep,arm in itertools.product(range(plan['repeats']),plan['arms']):
            p=root/'runs'/point['id']/str(rep)/arm
            files=list(p.glob('attempt-*/official.json'))
            if len(files)>1:raise ValueError('duplicate grade')
            if not files:continue
            folder=files[0].parent
            start=read(folder/'started.json')
            if (start['history'],start['image'],start['tmp'],start['plan'])!=(point['history_hash'],point['image'],point['tmp'],plan['id']):raise ValueError('seed mismatch')
            z=classify(point,folder)
            grade=read(files[0])['score']
            record=dict(task=point['task'],point=point['id'],arm=arm,repeat=rep,score=grade)
            summaries.append(dict(**record,**z))
            # Reuse the binary endpoint field for a fully objective secondary marker, explicitly renamed below.
            rows.append(dict(**record,route=z['route'],diagnostic=z['test_after_change']))
            for e in records(folder/'events.jsonl',Counter()):
                if e['type']=='draw':mix[e['unique']]+=1
    stats=summarize(rows)
    def names(x):
        return {k.replace('diagnostic','test_after_change').replace('route','topic'):names(v) for k,v in x.items()} if isinstance(x,dict) else x
    return dict(note='First matched topic and test runs are offline observable proxies only. Use blinded receipt annotation for meaningful diagnoses.',design=plan['id'],
                code=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),high_unique_actions=mix,results=names(stats),audit=summaries)
def main():
    import fcntl
    os.umask(0o077)
    root=OUT
    lock=(root/'local-audit.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    prev=-1
    while True:
        state=read(root/'state.json')
        done=state['phase']!='running'
        if prev!=state['scored'] or done:
            data=audit(root)
            path=root/'local-audit.tmp'
            path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
            path.replace(root/'local-audit.json')
            prev=state['scored']
            print(state['at'],prev,'graded, complete points',data['results']['points'],flush=True)
        if done or '--wait' not in sys.argv or not Path('/proc',str(state['pid'])).exists():return
        time.sleep(90)
if __name__=='__main__':main()
