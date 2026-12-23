"""Build a bounded, anonymous training prompt. Each scored attempt gets one record."""
from collections import Counter,defaultdict
import re,json
from engine import read,digest,check
from scan11 import BASE, PREV,sha
import generate10 as g

METRICS='tools failures repeats misses stalls read_stalls edits checks passes switches monitor_stalls evo_switched evo_kept review_veto'.split()
FLAGS={'repeat':'r','miss':'m','failure':'f','stalled':'s','after_edit':'e','rival':'v','memory':'a',
       'read_stall':'d','monitor_stall':'j'}
DECISIONS={'continue':'C','switch':'S','evo_switch':'X','evo_keep':'K','evo_skip':'V',
           'fork_switch':'F','fork_keep':'H'}
ACTIONS={'search':'s','read':'r','check':'t','shell':'b','edit':'e','other':'o'}
def token(action):
    m=re.fullmatch(r'([a-z]+)([+!?=*]*)',action)
    return ACTIONS[m[1]]+m[2]

def snippet(x):
    marks=''.join(FLAGS[k] for k in x['context'] if k in FLAGS)
    return marks+DECISIONS[x['decision']]+''.join(map(token,x['before']))+'>'+''.join(map(token,x['after']))

def arm(r):
    a=(BASE/r['path']).parents[1]
    path=a/('tape.json' if r['arm']=='parent' else 'prefix-proof.json')
    if not path.exists():return None
    pin=read(path)
    check(pin['task']==r['task'] and pin['arm']==r['arm'],'state proof mismatch')
    return (r['task'],pin['prefix_sha256'],pin['state_sha256'],
            pin.get('first_paid_logical',pin['logical_count']+1),
            pin.get('origin',{}).get('experiment',pin['experiment']))

def decisions(r):
    d=[]
    for line in (BASE/r['path']).read_bytes().splitlines():
        if not (b'decision' in line or b'fork9_selected' in line):continue
        e=json.loads(line);event=e.get('event')
        if event not in ('train_decision','r7_decision','fork9_selected'):continue
        state={'rival':'R','solo':'S',None:'-' }[e.get('state')]
        d.append(state+{'continue':'n','native':'n','contrast':'c','deepen':'d'}[e['action']])
    return ('P' if r['arm']=='parent' else 'B')+''.join(d)

def package():
    inv=read('inventory11.json'); features=read('features11.json')
    check(digest(inv)==features['inventory'],'wrong inventory')
    history=[read(PREV/('g%d-feedback.json'%i)) for i in (1,2)]
    check(all(h['selection']['selected']=='native' for h in history),'unexpected incumbent')
    for h in history:
        check(not any(r['task'] in g._encode(h) for r in inv['rows']),'identifier in feedback')
    keys={};contexts=defaultdict(Counter);records=[];labels=defaultdict(list)
    for r,z in zip(inv['rows'],features['rows'],strict=True):
        s=z['summary']
        check(z['job']==r['job'] and s['prefix_state']==('verified' if r['arm']=='child' else 'none'),
              'unverified training data')
        check(sha(BASE/r['path'])==r['sha'],'source journal changed')
        k=arm(r)
        idx=keys.setdefault(k,len(keys)) if k else '-'
        if k: labels[idx].append(r['score'])
        domain={'appworld':'A','swegym':'S'}[r['domain']]
        for f,counts in s['contexts'].items():
            if f in FLAGS or f in DECISIONS:
                contexts[domain+str(r['score'])+'/'+f].update(counts)
        name=re.search('r([0-9]+)',r['dataset'])
        version=('p' if 'pilot' in r['dataset'] else 'r'+name[1])
        records.append((r['task'], str(idx), domain, version, r['score'],decisions(r),
                        [s[m] for m in METRICS], [snippet(x) for x in s['examples']]))
    tasks={k:i for i,k in enumerate(sorted({r[0] for r in records}))}
    cols='n followed checked failed edited repeated switched progress'.split()
    msg=dict(split='train',objective=(
        'Infer a reusable workflow directly from all traces. Compare opposite outcomes within the same '
        'replayed state and task first. Treat unpaired trends as hypotheses. Protect successful cases '
        'of ordinary reading, testing and revision. Avoid allowing vetoes to suppress every useful '
        'alternative. Explain the relevant training pattern and the intervention in your diagnosis. '
        'This is observational data from different policies. Do not infer that a long run or a switch '
        'causes failure. Only official pass matters. Earlier trial reports overlap the r10 rows.'),
        record='anonymous domain A=AppWorld S=SWEGym + task number, fork state number (- means unpaired), '
               'generation p=pilot, official 0/1, P=full B=branch then decisions if logged (R=rival S=solo '
               '-=unspecified, n=native or continue c=contrast d=deepen), counts, windows. Rows sorted by task then state. '
               'Fork counts exclude replayed actions. Identical state numbers share a prefix. Counts: '+' '.join(METRICS),
        windows='Representative decision windows, not prevalence. Flags before capital: '+g._encode(FLAGS)+
                '. Capital decision '+g._encode(DECISIONS)+'. Up to 4 actions through trigger > up to 6 following. '+
                g._encode(ACTIONS)+' suffix + local pass ! failure ? empty = repeated * state change. '
                'Missing local pass is inconclusive, especially in AppWorld. Memory and rival sparsely recorded.',
        totals_legend='domain + official result / context -> '+' '.join(cols)+
                      '. Across all actions. Local windows overlap. progress = observed positive check.',
        totals={k:[v[m] for m in cols] for k,v in sorted(contexts.items())})
    for w in range(4,-1,-1):
        msg['rows']=[' '.join((domain+str(tasks[t]),state,version,str(score),decision,','.join(map(str,vec)),*windows[:w]))
                     for t,state,domain,version,score,decision,vec,windows in sorted(records)]
        msg['discordant_state_ids']=[i for i,l in labels.items() if len(set(l))>1]
        if len(g._encode([msg,history]).encode())+len(g.DESIGN.encode())<=94*1024:break
    check(w>=1 and len(msg['rows'])==inv['stats']['scored'],'incomplete prompt')
    stats=dict(**inv['stats'],states=len(labels),multi_branch=sum(len(x)>1 for x in labels.values()),
        divergent=sum(len(set(x))>1 for x in labels.values()),max_windows=w,
        windows=sum(min(w,len(r[-1])) for r in records),features=features['stats'])
    return [msg],history,stats
