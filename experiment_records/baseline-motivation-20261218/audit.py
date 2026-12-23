"""Offline motivation audit. All quantities are descriptive. No API or shell replay."""
import csv, hashlib, json, re
from pathlib import Path
from collections import Counter, defaultdict
from statistics import median

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
LONG = OUT.parent/'longcli-comparison-20261009'
RAW = OUT.parent/'longcli-dsh20-byte-context-repair-20261006/received'
REC = ROOT/'reports/hld-recuris-mechanisms-20261022/audit-results.json'
ILL = ROOT/'projects/hld-recuris-expansion-20261020/audit-three-20261021'
def load(path):
    return json.loads(path.read_bytes())
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def rows(path):
    with path.open('rb') as f:
        for line in f:
            if line.strip():
                yield json.loads(line)
def table(name,entries):
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(entries[0]))
        w.writeheader()
        w.writerows(entries)
def streak(ids):
    last=None
    top=n=0
    for i in sorted(ids):
        n=n+1 if i-1==last else 1
        top=max(top,n)
        last=i
    return top

def longcli():
    archive=load(LONG/'behavioral-audit.json')
    scores=load(LONG/'public-snapshot.json')
    assert archive['audit_code_sha256']==sha(LONG/'audit_behavior.py')
    methods=['dsh','recuris_frozen','taco','lats']
    tab,groups,ids=[],{},None
    for method in methods:
        def cohort(data):
            g,=[x for x in data['groups'] if x['method']==method and x['budget']=='small']
            return g
        g,s=cohort(archive),cohort(scores)
        assert g['name']==s['name']
        score={x['task']:x for x in s['rows']}
        assert set(score)=={t['task'] for t in g['tasks']} and len(g['tasks'])==len(score)==20
        if ids is None:ids=set(score)
        assert ids==set(score)
        assert [s['capacity'][key] for key in ['max_tokens','input_bytes','max_tools']]==[4096,48000,600]
        for t in g['tasks']:
            task=t['task']
            y=score[task]
            assert y['scored'] and not y.get('engineering_fault') and not y.get('model_fault')
            assert y['tools']==t['expected_tools']==t['captured']==t['counts']['total'] and not t['issues']
            calls=t['captured']
            reason=t['reasons']
            old=reason.get('read_returns_only_already_observed_facts',0)
            again=reason.get('unchanged_known_failure_repeated',0)
            unk=t['counts'].get('unknown',0)
            pairs={int(k) for k,v in t['confirmed_pairs']}
            assert old+again==t['counts'].get('redundant',0)==len(pairs)
            tab.append(dict(method=method,task=task,passed=int(y['official_success']),functional=y['score'],
                        stop=y['stop_reason'],calls=calls,known_read=old,unchanged_failure=again,
                        confirmed=old+again,unknown=unk,max_consecutive=streak(pairs),
                        flagged_fraction=(old+again)/calls if calls else None,
                        findings_sha256=t['findings_sha256'],grade_sha256=y['report_sha256']))
        m=[x for x in tab if x['method']==method]
        groups[method]={k:sum(x[k] for x in m) for k in ['passed','calls','known_read','unchanged_failure','confirmed','unknown']}
        groups[method].update(affected=sum(x['confirmed']>0 for x in m),
            affected_pass=sum(x['passed'] and x['confirmed']>0 for x in m),
            unflagged_failure=sum(not x['passed'] and x['confirmed']==0 for x in m),
            macro_median=median(x['flagged_fraction'] for x in m if x['calls']),
            micro=groups[method]['confirmed']/groups[method]['calls'])
    table('longcli.csv',tab)
    dsh=cohort_for(archive,'dsh')
    ds=[]
    for t in dsh['tasks']:
        task=t['task']
        f=RAW/('dsh--'+task)/'events.jsonl'
        if not f.is_file(): continue
        assert sha(f)==t['source_files'][0]['sha256']
        tools=[x for x in rows(f) if x.get('event')=='tool_result' and 'workspace_before' in x]
        # Concurrent tools can return out of order. Compare dispatches by their sequence ID.
        tools.sort(key=lambda x:x['seq'])
        assert [x['seq'] for x in tools]==list(range(1,t['captured']+1))
        seen=set()
        same=[]
        args=[]
        confirmed={int(k) for k,v in t['confirmed_pairs']}
        eligible=0
        for e in tools:
            inp={k:v for k,v in e['arguments'].items() if k not in ('description','timeoutMs')}
            key=(e['name'],json.dumps(inp,sort_keys=True))
            args.append(key)
            if e['name']!='read' or e['result'].get('isError') or not e['workspace_before'] or e['workspace_before']!=e['workspace_after']:continue
            eligible+=1
            signature=(key,e['workspace_before'],json.dumps(e['result'],sort_keys=True))
            if signature in seen:same.append(e['seq'])
            seen.add(signature)
        ds.append(dict(task=task,calls=len(tools),stable_read=eligible,exact_return=len(same),
            adjacent=sum(args[k-1]==args[k-2] for k in same),flagged_overlap=len(set(same)&confirmed),file_sha=sha(f)))
        if task=='ap1400_2_hw35':
            tail=tools[26:]
            assert len(tail)==574 and set(range(27,601))<=confirmed
            assert len({e[k] for e in tail for k in ('workspace_before','workspace_after')})==1
            assert all(e['name']=='read' for e in tail) and len(set(args[26:]))==3
            assert all(a!=b for a,b in zip(args[26:],args[27:]))
            assert all(args[i]==args[i-3] and tools[i]['result']==tools[i-3]['result'] for i in range(29,600))
        if task=='61810_util':
            a,b,c=tools[39:42]
            assert a['arguments']['command']==c['arguments']['command']
            assert b['workspace_before']!=b['workspace_after'] and b['workspace_after']==c['workspace_before']
            assert 'infinite-recursion' in str(a['result']) and 'infinite-recursion' not in str(c['result'])
    table('dsh_reads.csv',ds)
    groups['stable_read_subset']={k:sum(r[k] for r in ds) for k in ['calls','stable_read','exact_return','adjacent','flagged_overlap']}
    groups['stable_read_subset'].update(n=len(ds),affected=sum(x['exact_return']>0 for x in ds),
         top_four=sum(sorted((x['exact_return'] for x in ds),reverse=True)[:4]),
         missing=sorted(ids-{x['task'] for x in ds}))
    return groups

def cohort_for(archive,method):
    selected,=[g for g in archive['groups'] if g['method']==method and g['budget']=='small']
    return selected

def recuris():
    snap=load(REC)['records']
    logs={l['sha']:l for l in load(OUT/'checks.json')}
    results={};detail=[];transitions=[]
    for name,groups,state in [('TB2',['TB2-50','TB2-39'],'done'),('AppWorld',['AppWorld-70'],'graded')]:
        eligible=[x for x in snap if x['arm']=='recuris' and x['group'] in groups]
        good=[x for x in eligible if x['run_state']==state and x['score'] in (0,1)]
        assert len(good)==len({x['task'] for x in good})
        for x in good:
            path,=x['log_files']
            h=x['sha256'][path]
            log=logs.pop(h)
            calls=log['checks']
            assert len(calls)==x['events'].get('verification_execution_complete',0)
            assert log['completions']==x['events'].get('llm_stream_end',0)
            zero=sum(y['exit']==0 for y in calls)
            assert zero==x['events'].get('verification_exit_0',0)
            done=set(x['final']['goals'])=={'done'} and x['final']['goals']['done']>0
            strict=not (x['errors'] or x['events'].get('engineering_error') or x['final'].get('faults'))
            detail.append(dict(benchmark=name,task=x['task'],official=x['score'],done=int(done),
                checks=len(calls),exit0=zero,missing_exit=sum(c['exit'] is None for c in calls),
                green=int(done and len(calls)>0 and zero==len(calls)),strict=int(strict),log_sha=h))
            last={}
            for c in calls:
                assert c['goal'] and c['command']
                prev=last.get(c['goal'])
                last[c['goal']]=c
                if prev and prev['exit'] not in (None,0):
                    transitions.append(dict(benchmark=name,task=x['task'],goal=c['goal'],
                        line_before=prev['n'],line_after=c['n'],exit_before=prev['exit'],exit_after=c['exit'],
                        same=int(prev['command']==c['command']),intervening_tool_observations=c['observations']-prev['observations']))
        part=[r for r in detail if r['benchmark']==name]
        trans=[t for t in transitions if t['benchmark']==name]
        same=[t for t in trans if t['same']]
        out=dict(inventory=len(eligible),eligible=len(good),checks=sum(x['checks'] for x in part),
                 exit0=sum(x['exit0'] for x in part),missing_exit=sum(x['missing_exit'] for x in part),
                 nonzero=sum(x['checks']-x['exit0']-x['missing_exit'] for x in part),rechecked=len(trans),
                 same_command=len(same),same_to_zero=sum(x['exit_after']==0 for x in same),
                 same_tasks=len({x['task'] for x in same}),same_to_zero_tasks=len({x['task'] for x in same if x['exit_after']==0}),
                 same_without_intervening_observation=sum(x['intervening_tool_observations']==0 for x in same))
        for flag in ['done','green']:
            for clean in (True,False):
                subset=[x for x in part if x[flag] and (not clean or x['strict'])]
                out[flag+('_strict' if clean else '')]=dict(total=len(subset),failed=sum(x['official']==0 for x in subset))
        results[name]=out
    assert not logs
    table('recuris.csv',detail)
    table('rechecks.csv',transitions)
    return results

def examples():
    case=ILL/'log-summary-date-ranges'
    live=case/'recuris/agent/live'
    timeline=list(rows(live/'dsh.jsonl'))
    ev=list(rows(live/'recuris/events.jsonl'))
    raw=timeline[11]['result']
    generated=timeline[16]['result']
    first=int(re.search(r'(\d+) \[ERROR\]',raw)[1])
    second=int(re.search(r'total,ERROR,(\d+)',generated)[1])
    assert (first,second)==(14160,16774)
    assert 'today,ERROR,414' in generated
    assert all(r'\b(ERROR|WARNING|INFO)\b' in ev[i-1]['arguments']['command'] for i in (47,95,184))
    assert [e['exit_code'] for e in ev if e['event']=='verification_execution_complete']==[0,1,1,0,0]+[0]*6
    assert sum(x['type']=='tool_call' for x in timeline[17:])==13
    reference=list(rows(case/'hld/agent/live/dsh.jsonl'))[58]['result']
    assert '370 [ERROR]' in reference and '414' in reference and '[WARNING]' in reference
    report=(case/'recuris/verifier/test-stdout.txt').read_text(encoding='utf8',errors='replace')
    assert "Expected row ['today', 'ERROR', '370'], got ['today', 'ERROR', '414']" in report
    return dict(level_total=first,keyword_total=second,excess=second-first,
                output_today=414,official_today=370,after_conflict=13,verifications=11,
                trace_sha=sha(live/'recuris/events.jsonl'),terminal_sha=sha(live/'dsh.jsonl'))
if __name__=='__main__':
    assert __debug__
    data=dict(longcli=longcli(),recuris=recuris(),log_summary=examples(),
              inputs={str(p.relative_to(ROOT)):sha(p) for p in [LONG/'public-snapshot.json',
                         LONG/'behavioral-audit.json',REC,OUT/'checks.json']})
    (OUT/'results.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(data['longcli']))
    print(json.dumps(data['recuris']))
