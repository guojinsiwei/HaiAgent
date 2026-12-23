"""Immutable allocation and offline checks for the motivation study."""
from state import *
from collections import Counter,defaultdict
import csv,itertools
STAGES=('early','stable','changed')
DIRS=('app','cli','swe')
PLAN=R/'lock.json'
EXP='motivation-formal-20261219'
def key(i):return R/'frozen'/getkey(i)/'verified.json'
def allocation():
    rows=list(csv.DictReader((R/'assignments.csv').open(encoding='utf-8-sig')))
    assert len(rows)==len({r['blind_id'] for r in rows})==2160
    matrix=defaultdict(list)
    for row in rows:
        assert re.fullmatch('[0-9a-f]{14}',row['blind_id'])
        assert row['execution_T']=='0.3'
        matrix[row['slot']].append(row)
    expected=set(itertools.product(STAGES,['none','prior','neutral'],['0.3','1.0']))
    assert len(matrix)==30
    for slot,rr in matrix.items():
        seeds={r['seed'] for r in rr}
        assert len(rr)==72 and len(seeds)==4
        assert len({r['seed'] for r in rr if r['execute5']=='1'})==1
        for seed in seeds:
            rs=[v for v in rr if v['seed']==seed]
            assert {(v['state'],v['hint'],v['propose_T']) for v in rs}==expected
            assert len({v['execute5'] for v in rs})==1
    return rows
def files():
    names=['formal.py','state.py','engine.py','design.py','assignments.csv','cohort.json','review.json','cli/sources.json','REGISTER.md']
    for d in DIRS:names.extend(d+'/'+n for n in ['manifest.json','cards.json','adapter.py'])
    return {p:sha(R/p) for p in names}
def reference(c,by):
    x=by[c['job']]
    p=R.parent/x['batch']/('five' if x['wave']=='A' else 'live')/'runs'/x['job']/'parent/audit'
    j=read(p/'pair-identity.json');o=read(p/'official.json')
    assert j['task']==o['id']==x['id'] and j['source']==x['source'] and o['score']==1
    z=(p/'dsh.jsonl').read_bytes().splitlines()
    assert c['lines']
    for i in c['lines']:
        a,b=map(json.loads,z[i-1:i+1])
        assert a['type']=='tool_call' and b['type']=='tool_result' and a['callId']==b['callId'] and b['status']=='completed'
    return dict(job=x['job'],task=x['id'],lines=c['lines'],proof={k:sha(p/k) for k in ['pair-identity.json','official.json','dsh.jsonl']})
def render(i,path,note):
    p=message(i,path,note)
    return p.replace('Reply with only the next tool invocation on a single line. No analysis, code fences, or commentary.',
        'On one line give the specific question to test (under 80 characters), then the separator || and one tool call. No explanation.').replace(
        'Respond with one JSON object only.', 'After || write just one JSON object.').replace(
        '\nNext action:<|im_end|>','\nFormat: question || tool call\nYour next test:<|im_end|>')
def matched(m,i,path,c):
    n=len(m.tokens(render(i,path,c)))
    for base in ('This archived entry refers to a past session. Its catalog reference is','Archived entry','Record'):
        top=' north south east west center river hill park lake field garden street square road lane'.split()
        for k in range(0,80):
            txt=base+' '+' '.join(top[j%len(top)] for j in range(k))+'.'
            t=len(m.tokens(render(i,path,txt)))
            if t==n:return txt
            if t>n+1:break
    raise ValueError(('no matched control',n))
def lock():
    if PLAN.exists():return verify()
    rows=allocation()
    cohort=read(R/'cohort.json')
    old={x['id'].split(':')[-1] for x in cohort}
    by={x['job']:x for x in cohort if x['arm']=='delta_v4' and x['score']==1}
    rev=read(R/'review.json')
    hashes=files()
    m=Model();tot=Counter();tasks={}
    for d in DIRS:
        cards=read(R/d/'cards.json')
        for i in data(d):
            b=i['benchmark'];t=i['task']
            assert t not in old and BENCH[b]==d
            tot[b]+=1
            slot=b+'-'+str(tot[b]).zfill(2)
            doc=read(key(i))
            assert doc['model_success'] and doc['task']==t
            # Two different song IDs can have the same membership. Repeating the
            # observation on the same entity would leak the outcome, so reject it.
            for st in doc['overlap']:
                last=doc['paths'][st][-1]
                assert d=='app' and st=='stable'
                a=json.loads(last['action'])
                assert a['api']=='spotify.show_song_privates'
                for prior in doc['paths']['early']:
                    if prior['output']==last['output']:
                        u=json.loads(prior['action'])
                        assert u['api']==a['api'] and u['args']['song_id']!=a['args']['song_id']
            assert doc['stamp']==digest([i,sha(adapter(i).__file__),sha(R/'state.py'),sha(R/'engine.py')])
            trace=doc['paths']
            assert all(trace[k][:len(trace['early'])]==trace['early'] for k in STAGES)
            card=cards[t];proof=reference(card,by)
            notes={};counts={}
            for st,path in trace.items():
                assert digest(path)==doc['hashes'][st] and all(x['valid'] for x in path)
                cue=card['text']
                control=matched(m,i,path,cue)
                notes[st]=dict(prior=cue,neutral=control,none=None)
                counts[st]={h:len(m.tokens(render(i,path,v))) for h,v in notes[st].items()}
                assert counts[st]['prior']==counts[st]['neutral'] and max(counts[st].values())<5000
            assert len(set(v['neutral'] for v in notes.values()))==1
            tasks[slot]=dict(item=i,sha=sha(key(i)),paths=doc['hashes'],notes=notes,review=rev[t],tokens=counts,source=proof)
    assert set(tasks)=={v['slot'] for v in rows} and len(set(x['item']['task'] for x in tasks.values()))==30
    assert set(tot)==set(BENCH) and set(tot.values())=={6}
    plan=dict(experiment=EXP,created=now(),identity=m.identity,files=hashes,tasks=tasks,
        n=len(rows),n5=sum(int(r['execute5']) for r in rows),max_valid=5,max_attempts=8)
    assert plan['n5']==540
    save(PLAN,plan)
    (R/'lock.sha256').write_text(sha(PLAN)+'\n')
    print('LOCK',sha(PLAN),tot,Counter(v['review']['tier'] for v in tasks.values()),flush=True)
    return verify()
def verify():
    assert (R/'lock.sha256').read_text().strip()==sha(PLAN)
    plan=read(PLAN)
    assert plan['files']==files()
    for v in plan['tasks'].values():assert sha(key(v['item']))==v['sha']
    return plan
if __name__=='__main__':lock()
