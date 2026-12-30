"""Reconstruct each request on example-host. Only numeric results and hashes return."""
import sys,json,gzip,base64,hashlib,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent
L=D.parent/'delta-v4d-lite-20261227'
sys.path.insert(0,str(L))
from usage import rows,usage
def sha(b):return hashlib.sha256(b).hexdigest()
jobs=[x for x in rows if x['arm']=='delta_v4d']
assert len(jobs)==101
if len(sys.argv)>1:jobs=jobs[:int(sys.argv[1])]
w=D.parents[1]
project=w/'Delta_v4D_Flow'
panels=(project/'src/panel-updates.mjs').read_bytes()
flow=(project/'src/solver-flow.mjs').read_text(encoding='utf-8').replace("import {createHash} from 'node:crypto';",'')
guides=subprocess.check_output(['node','--no-warnings','--loader','../HLD_cli/scripts/offline-dependency-loader.mjs','--input-type=module','-e',"""
import {FULL_INSTRUCTION} from './src/full-integration.mjs';
import {semanticTaskInstruction} from './src/semantic-planner.mjs';
import {CONTRACT_GUIDANCE} from './src/public-contract.mjs';
import {FLOW_POLICY} from './src/solver-flow.mjs';
console.log(JSON.stringify([semanticTaskInstruction(FULL_INSTRUCTION),CONTRACT_GUIDANCE+'\\n'+FLOW_POLICY]));
"""],cwd=project).decode().strip()
flow+='\nconst [beforeGuide,afterGuide]='+guides+';\n'
decoder=(w/'HLD_v7_compact/verification/decode-panel-delta.mjs').read_text().split('\n',1)[1]
frames="""function frames(input) {
 const chunks=[];
 for (let pos=0;pos<input.length;){
   const {buffer,engine}=zstdDecompressSync(input.subarray(pos),{info:true});
   if(!engine.bytesWritten)throw Error("invalid frame");
   chunks.push(buffer);pos+=engine.bytesWritten;
 }
 return Buffer.concat(chunks).toString().trimEnd().split('\\n').map(JSON.parse);
}"""
worker=(D/'replay.mjs').read_text().replace('/*INCLUDE*/',panels.decode()+'\n'+flow+'\n'+decoder+'\n'+frames+'\nconst jobs='+json.dumps([[x['folder'],x['grade_sha']] for x in jobs])+';')
remote=r"""
import tokenizers,json,sys,urllib.request,hashlib,os,subprocess,base64,gzip
os.environ['RAYON_NUM_THREADS']='4'
digest='8f9f37ca37fdc4f5fd36d5cf4d3b0e8392edb4e894fd10cc0d70b4957c8633cf'
data=urllib.request.urlopen('https://modelscope.cn/models/deepseek-ai/DeepSeek-V4-Flash/resolve/b630841971f51c7de8ffde8ef8942e717adae799/tokenizer.json',timeout=30).read(12000000)
assert hashlib.sha256(data).hexdigest()==digest
tok=tokenizers.Tokenizer.from_buffer(data)
p=subprocess.Popen(['/EXAMPLE_WORKSPACE/delta2-evo-pilot-20261214/assets/node/bin/node','--input-type=module','-e',gzip.decompress(base64.b64decode(code)).decode()],stdout=subprocess.PIPE)
out=[]
for line in p.stdout:
    row,blocks=json.loads(line)
    old=new=0
    for i in range(0,len(blocks),16):
        chunk=blocks[i:i+16]
        counts=tok.encode_batch([s for s,n in chunk],add_special_tokens=False)
        for (_, (a,b)),c in zip(chunk,counts,strict=True):
            n=len(c.ids)
            old+=a*n
            new+=b*n
    row.update(old=old,new=new)
    out.append(row)
    if len(out)%20==0:print(len(out),'sessions',file=sys.stderr)
assert p.wait()==0
print(json.dumps(dict(rows=out,tokenizer=digest,tokenizers=tokenizers.__version__)))
"""
cmd='cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && /EXAMPLE_WORKSPACE/tb2-delta-recuris-paired36-relaycore-20261206-example-host/incoming/venv/bin/python -B -'
prog="code="+repr(base64.b64encode(gzip.compress(worker.encode())))+'\n'+remote
report=json.loads(subprocess.check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','research-host.invalid',cmd],input=prog.encode(),timeout=580))
assert len(report['rows'])==len(jobs)
report.update(panel_sha256=sha(panels),replay_sha256=sha(worker.encode()),model='deepseek-flash',basis='Original physical counts minus local tokenizer difference on replaced panel blocks and verified system manual strings. Fixed historical commands, responses, user data, auxiliary roles and compaction boundaries.')
for x,r in zip(jobs,report['rows']):
    if 'failed' in r:print(r);continue
    stats=usage[x['folder']]
    sg=stats['solver']
    r.update(grade_sha=x['grade_sha'],bench=x['bench'],score=x['score'],officialPrompt=sg['hit']+sg['miss'],officialCalls=sg['calls'],original=sum(t['total'] for t in stats.values()))
    r['net']=r['old']-r['new']
    r['estimate']=r['original']-r['net']
rpt=[r for r in report['rows'] if 'failed' not in r]
for which in ['all','pass','fail','AppWorld','SWE','TB2.1']:
    selected=[r for r in rpt if which=='all' or which==r['bench'] or which==('pass' if r['score'] else 'fail')]
    if not selected:continue
    total={k:sum(r[k] for r in selected) for k in 'original old new estimate net requests checked lost input officialPrompt officialCalls folds extra manual slim'.split()}
    print(which,len(selected),total,round(100*total['net']/total['original'],2),'%')
(D/('replay-sample.json' if len(jobs)<101 else 'replay-result.json')).write_text(json.dumps(report,indent=2))
assert len(jobs)==len(rpt) and all(x['manual']==x['requests']==x['checked'] for x in rpt)
