"""Read stored receipts, never execute commands from them. No LLM calls."""
from pathlib import Path
import csv,hashlib,json,re,collections,sys
ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'semantic-audit-20261218'
def read(p):return json.loads(p.read_bytes())
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=1),encoding='utf8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pilot():
    mm=read(OLD/'tb2/manifest.json')
    tr=read(OLD/'tb2/turns.json')
    for line in (OLD/'tb2/traces.jsonl').read_text(encoding='utf8').splitlines():
        r=json.loads(line)
        eq=lambda x:(x['method'],x['task'])==(r['method'],r['task'])
        m=next(x for x in mm if eq(x))
        hist=next(x for x in tr if eq(x))['hist']
        t=0;ref={}
        for ev,k in hist:
            if ev=='request' and k=='solver':t+=1
            if ev=='tool':ref[k]=t
        r['steps']=[a for a in r['steps'] if not re.match(r'^Error: (invalid justification|sandbox escalation)',a.get('out') or '',re.I)]
        for i,a in enumerate(r['steps'],1):a.update(turn=ref[a['meter']],n=i)
        yield dict(r,source=m['trial'],pair='pilot62/'+m['task'],model='gpt-6.2-sol',score=m['score'],benchmark='tb2',legacy=next(k for k,v in read(OLD/'tb2/mapping.json').items() if eq(v)))
bad=re.compile(r"""(?ix)
(?<![\w.])(?:[1-9]\d*\s+(?:failed|failures?|errors?|failing|mismatches)\b|failures?[=:]\s*[1-9]|errors?[=:]\s*[1-9])
|(?:^|\n)\s*(?:E\s+assert\b|FAILED\s+\S|FAIL:|ERROR:\s|FAIL\b|ERROR\s+\S+::|FAILURES\b|not\ ok\b|\[FAILED\])
|AssertionError|Traceback\ \(most\ recent|exception\ in\ thread|[a-zA-Z]+(?:Exception|Error):\s|panic:|segmentation\ fault|core\ dumped|uncaught\ exception
|(?:make|gmake|cmake|ninja|ld)(?:\[\d+\])?:\s+(?:\*\*\*|error|fatal|build\ stopped)|undefined\ reference|fatal\ error:|error\[[A-Z]\d+\]|:\d+(?::\d+)?:\s*(?:fatal\ )?error:|compilation\ terminated
|(?:configure|build|compilation|install|compiling|tests?|verification|validation|assertion|check|suite|merge|execution|evaluation|compile)(?:\s+\w+){0,2}\s+(?:fail(?:s|ed|ure)?|errors?)\b
|CONFLICT\ \(|[Cc]onfigure:\ error|CMake\ Error|(?:^|\s)fatal:\ |expected.{0,70}(?:but\ got|actual|received|instead|found)|(?:not\ equal|mismatch|invalid\ (?:result|format|response)|wrong\ answer|no\ short\ mate|not\ found:\ /app/|permission\ denied)
|HTTP/\S+\s+[45]\d\d|(?:http|status(?:_code)?)\s*[:=]\s*[45]\d\d
|(?:success|passed|valid|matches|ok|correct|equal|verified|allclose)[\s'":=]+false\b|(?:\bfalse\b|\bfailed\b)\s*(?:\n|$)
|(?:exit(?:ed)?(?:\s+with)?(?:\s+code)?|returncode|status|rc)[\s:=]+[1-9]\d*\b""")
readcmd=re.compile(r'^(?:read|grep|glob|read_image|edit|write|list|search|job_list)\b\s*\{',re.I)
def signal(a):
    c=str(a['cmd']).strip();o=str(a['out'])
    if readcmd.match(c) and not re.search(r'(?:\.log|/logs/|test.results?|\.out\b)',c,re.I):return False
    return bool(bad.search(o)) or str(a.get('exit','')) not in ('0','0.0','None','null','False','','-1')
def make(tag,records):
    dest=ROOT/'blind'/tag;dest.mkdir(exist_ok=True,parents=True)
    mm={};hits=0;na=0
    for r in records:
        k=hashlib.sha256((r['source']+'|'+r['method']+'|'+r['task']).encode()).hexdigest()[:9]
        steps=r['steps']
        assert k not in mm and all(int(a['n'])==i for i,a in enumerate(steps,1)),k
        cand=[a['n'] for a in steps if signal(a)]
        hits+=bool(cand);na+=len(steps)
        if 'legacy' in r:k=r['legacy']
        dump(dest/(k+'.json'),dict(task=r['task'],hits=cand,steps=[{b:a.get(b) for b in ('n','turn','cmd','out','exit')} for a in steps]))
        mm[k]={key:r.get(key) for key in ('pair','benchmark','task','method','model','score','source')}
        mm[k].update(n=len(steps),hits=cand)
    dump(ROOT/(tag+'.key.json'),mm)
    print(tag,len(mm),na,'candidate',hits)
if __name__=='__main__':
    for f in sys.argv[1:] or ['pilot']:
        if f=='pilot':make('pilot',pilot())
        else:
            p=ROOT/f
            make(p.parent.name,(json.loads(l) for l in p.open(encoding='utf-8-sig') if l.strip()))

