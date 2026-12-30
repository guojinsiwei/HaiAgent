"""Read-only example-host extractor. TABLES contains only task, index, arm, score and SWE receipt path."""
import re, sys, json, gzip, hashlib, collections
from pathlib import Path as P
def read(f):
    return json.loads(f.read_bytes())
def sha(x):
    return hashlib.sha256(x).hexdigest()
def digest(s):
    return sha(s.encode('utf8',errors='replace'))[:16]

# A closed grammar, shared by all four methods. No descriptions, prompts or scores.
FILES = re.compile(r'(?<![\w.])(?:[/\w.-]+/)?[a-zA-Z_0-9][\w.-]*\.(?:pyi?|cpp|c|cc|h|sh|toml|yaml|yml|cfg|csv|tsv|toml|ini|json|ipynb|txt|md|vim|log|js|rst|dat|npy|ts|html|xml|sql|rs|go|java)\b')
API = re.compile(r'\b(?:apis?\.)?(amazon|api_docs|file_system|gmail|phone|simple_note|splitwise|spotify|supervisor|todoist|venmo)\.([a-zA-Z_]\w*)\s*\(')
SHELL = re.compile(r'(?m)(?:^|&&|\|\||[;|])\s*(?:[\w]+=[^ \n]+\s+)*(?:sudo\s+)?(?:[./\w-]+/)?([a-zA-Z][\w.+-]*)')
OPS = {}
for category, names in {
    'read':'read cat head tail less more nl cut wc file stat strings',
    'find':'search grep rg egrep fgrep glob find ls tree pwd which whereis',
    'write':'edit write multiedit multi_edit apply_patch patch tee touch mkdir cp mv rm chmod',
    'compare':'diff cmp comm sha256sum md5sum',
    'test':'pytest py.test tox nosetests unittest',
    'build':'make cmake gcc g++ clang cargo pip pip3 npm uv apt apt-get',
    'run':'bash sh zsh python python3 awk perl node vim nvim sim ruby',
    'system':'ps top uname date env df du free id whoami',
}.items():
    for name in names.split(): OPS[name]=category

def signature(tool,inp,app):
    """Normalize one completed external action into a set of (operation, object) codes."""
    c=str(inp.get('command','')) if tool=='bash' else ''
    file=str(inp.get('file_path',inp.get('path','')))
    names=set()
    for v in FILES.findall(file+' '+c):
        if re.match(r'(?:/tmp/|/var/tmp/|/dev/|/proc/)',v):
            names.add('scratch');continue
        base=v.rsplit('/',1)[-1]
        names.add('file-'+digest(base))
    if app:
        calls={'api:'+digest(a+'.'+b) for a,b in API.findall(c)}
        if calls:return sorted(calls)
        if 'client.py' in c:
            return ['client:read' if '--read-only' in c else 'client:run']
    if tool!='bash':
        op=OPS.get(tool,'other')
    else:
        cmds=[x for x in SHELL.findall(c) if x not in ('cd','export','set','echo','printf','true','source','env','timeout')]
        first=cmds[0] if cmds else ''
        if first=='git':
            sub=re.search(r'\bgit\s+(status|diff|show|log|grep|blame|rev-parse|checkout|restore|add|apply|reset)\b',c)
            op='git-'+(sub[1] if sub else 'other')
        elif first=='sed':
            op='write' if re.search(r'\bsed\s+-\w*i',c) else 'read'
        elif re.search(r'\bpython[\d.]*\s+-m\s+(pytest|unittest)\b',c) or first in ('pytest','py.test'):
            op='test'
        elif first in ('cat','echo','printf') and re.search(r'(?<![=>])>{1,2}\s*[^&\s]',c):
            op='write'
        elif re.match(r'python[\d.]*$',first):
            op='run'
        else:
            op=OPS.get(first,'shell')
    return sorted(op+':'+x for x in (names or {'_'}))

def steps(d,app):
    completed=[];calls={};missed=0;excluded=0;submitted=False;gaps=[]
    with (d/'audit/dsh.jsonl').open() as f:
        for l in f:
            e=json.loads(l)
            if e['type']=='tool_call':
                calls[e['callId']]=(e,len(completed))
            if e['type']!='tool_result':continue
            call=calls.pop(e.get('callId'),None)
            if not call:
                missed+=1;gaps.append(len(completed));continue
            call=call[0]
            tool=call['tool'];inp=call['input'];result=str(e.get('result',''))
            if (tool.startswith('kz_') or tool in ('skill','exit_plan_mode') or not isinstance(inp,dict)
                or re.search(r'"executed"\s*:\s*false',result[:190])
                or (e.get('status')=='error' and tool in ('edit','write'))):
                excluded+=1;continue
            if submitted:continue
            completed.append(signature(tool,inp,app))
            if app:
                for a in re.findall(r'APPWORLD_AUDIT ([^\n]+)',result):
                    try: submitted=submitted or bool(json.loads(a).get('submitted'))
                    except ValueError: pass
    gaps.extend(i for e,i in calls.values())
    return completed[:min(gaps+[24])],len(completed),missed,len(calls),excluded



def touches(raw):
    # Coordinates refer only to the common base commit. Ignore context lines, hunk offsets
    # in the new file, and line numbers in temporary copies of the working tree.
    path=None; old=None
    edits=collections.defaultdict(list)
    for line in raw.splitlines():
        if line.startswith(b'diff --git '):
            path=old=None
        elif old is None and line.startswith(b'--- '):
            path=line[4:].split(b'\t')[0]
        elif old is None and line.startswith(b'+++ '):
            other=line[4:].split(b'\t')[0]
            if other!=b'/dev/null': path=other
            assert path
            if path.startswith((b'a/',b'b/')): path=path[2:]
        elif line.startswith(b'@@ '):
            hit=re.match(br'@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@',line)
            assert hit and path
            old=int(hit[1])+(hit[2]==b'0')
        elif old is not None:
            if line.startswith(b' '):old+=1
            elif line.startswith(b'-'):
                edits[path,old,b'-'].append(line[1:])
                old+=1
            elif line.startswith(b'+'):edits[path,old-1,b'+'].append(line[1:])
    return edits

def patch_features(d,p):
    files=list(P('.').glob('eager-swe?-20261227/points/'+p['id']+'/base.diff'))
    assert len(files)==1
    initial=files[0].read_bytes()
    assert sha(initial)==p['patch']
    old=touches(initial);new=touches((d/'workspace.diff').read_bytes())
    result=set();loc=set()
    for k in set(old)|set(new):
        if old.get(k)==new.get(k):continue
        path,n,kind=k
        file=path.decode(errors='replace')
        if not file.endswith('.py'):continue
        if re.search(r'(^|/)(?:tests?|testing|docs?|examples?|benchmarks?)/|(^|/)test[^/]*\.py$|_test\.py$',file):
            continue
        token=digest(file)
        loc.add(token+':'+str(n)+kind.decode())
        result.add(token)
    return dict(files=sorted(result),locations=sorted(loc),before=p['pre_tests']['FAIL_TO_PASS'],
                guard=p['pre_tests']['PASS_TO_PASS'])

def safe(d):
    assert P.cwd() in d.resolve().parents and not d.is_absolute() and '..' not in d.parts
    return d

rows=[];sources={};manifest={}
def take(d,t,n,arm,expected=None):
    safe(d)
    f=d/'official.json';g=read(f)
    assert (g.get('task')==t or (g.get('id')==g.get('benchmark','')+':'+t and 'task' not in g)) and g['repeat']==n and g['score'] in (0,1)
    assert g['arm']==('high' if arm=='eager' else arm)
    b=P(d.parts[0])
    if (b.name,t) not in sources:
        plan=read(b/('backend-plan.json' if arm=='eager' else 'design.json'))
        for p in plan['points']:sources[b.name,p['task']]=(plan,p)
    plan,p=sources[b.name,t]
    assert plan['id']==g['plan'] and g['point']==p['id'] and p['id']==d.parents[2].name
    assert plan['turns']==200
    point=p['id']
    if arm=='eager':
        assert g['method']=='eager-adapt'
        assert read(d/'injected.json')['source']==plan['inputs'][point+'/high']
    if b.name=='swe-verified-r2-extra5-20261224' and t.endswith('-4661'):
        f=b/'maintenance-2257/regrade-4661'/'-'.join(d.parts[-3:])/'corrected.json'
        correction=read(f)
        assert correction['accepted'] and correction['original_grade_id']==g['grade_id']
        g.update(correction['grade'])
    if expected is not None: assert g['score']==expected,(t,n,arm)
    if 'patch_sha256' in g:
        bench='SWE'
        assert sha((d/'workspace.diff').read_bytes())==g['patch_sha256']
        a=g['tests']['FAIL_TO_PASS'];h=g['tests']['PASS_TO_PASS']
        sub=[a[0],sum(a),h[0],sum(h)]
    else:
        assert g['score']==read(d/'audit/official.json')['score']
        if 'pass_count' in g:
            bench='AppWorld';sub=[g['pass_count'],g['total_count']]
        else:
            bench='TB2.1';z=g['tests'];sub=[z['passed'],sum(z[k] for k in ('passed','failed','skipped','other','pending'))]
    obs=read(d/'audit/device/identity.json')['observations']
    assert obs
    actions,count,missing,pending,excluded=steps(d,bench=='AppWorld')
    models=collections.Counter()
    with (d/'physical.jsonl').open() as fh:
        for l in fh:
            z=json.loads(l)
            if z.get('posted') and z.get('event')!='start':
                models[tuple(z.get(k) for k in ('endpoint','requested','returned','version','snapshot','fingerprint','temperature','role'))]+=1
    rows.append(dict(task=t,point=point,cut=p.get('cut'),repeat=n,arm=arm,bench=bench,
                     grade_sha=sha(f.read_bytes()),attempt=d.name,folder=str(d),
                     trace_sha=sha((d/'audit/dsh.jsonl').read_bytes()),observations=obs,score=int(g['score']),
                     subtests=sub,patch=patch_features(d,p) if bench=='SWE' else None,actions=actions,total_actions=count,unmatched=missing,unreturned=pending,
                     internal_or_blocked=excluded,versions=[[*z,v] for z,v in models.items()]))
for t,n,arm,expected,path in TABLES[0]:
    assert path.split('/')[0] in ('dsh-v4-rs200-official-20261223-r2','swe-verified-r2-clean60-20261224','swe-verified-r2-clean60-t14-20261224','swe-verified-r2-high13-20261224','swe-verified-r2-extra5-20261224')
    take(P(path),t,n,arm,expected)
d=P('tb-app-fork-20261225')
src=read(d/'design.json')
pts={p['task']:p['id'] for p in src['points']}
for t,n,arm,expected in TABLES[1]:
    matches=list((d/'runs'/pts[t]/str(n)/arm).glob('attempt-*/official.json'))
    assert len(matches)==1
    take(matches[0].parent,t,n,arm,expected)
for name in ('swe0','swe1','tba'):
    b=P('eager-'+name+'-20261227')
    for p in read(b/'backend-plan.json')['points']:
        for n in range(5 if name=='tba' else 10):
            matches=[a for base in ('runs','runs8') for a in (b/base/p['id']/str(n)/'high').glob('attempt-*/official.json')]
            assert len(matches)<=1
            if matches:take(matches[0].parent,p['task'],n,'eager')
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(rows=rows),separators=(',',':')).encode()))
