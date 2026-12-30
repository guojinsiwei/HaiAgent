import sys,subprocess,json,base64,gzip
from pathlib import Path
D=Path(__file__).resolve().parent
L=D.parent/'delta-v4d-lite-20261227'
sys.path.insert(0,str(L))
from usage import rows
jobs=[[x['folder'],r['session'],x['bench']] for x,r in zip((x for x in rows if x['arm']=='delta_v4d'),json.loads((L/'replay-result.json').read_bytes())['rows'],strict=True)]
decoder=(D.parents[1]/'HLD_v7_compact/verification/decode-panel-delta.mjs').read_text().split('\n',1)[1]
frames=r"""function frames(input) {
 const chunks=[];
 for (let pos=0;pos<input.length;){
   const {buffer,engine}=zstdDecompressSync(input.subarray(pos),{info:true});
   if(!engine.bytesWritten)throw Error("invalid frame");
   chunks.push(buffer);pos+=engine.bytesWritten;
 }
 return Buffer.concat(chunks).toString().trimEnd().split('\n').map(JSON.parse);
}"""
script=(D/'details.mjs').read_text().replace('/*INCLUDE*/',frames+'\n'+decoder+'\nconst jobs='+json.dumps(jobs)+';').replace('const args=JSON.parse(act.arguments||\'{}\')','let args;try{args=JSON.parse(act.arguments||\'{}\')||{}}catch{continue} const unused=0')
cmd='cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && /EXAMPLE_WORKSPACE/delta2-evo-pilot-20261214/assets/node/bin/node --input-type=module -'
r=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes','research-host.invalid',cmd],input=script.encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=160)
if r.returncode:
 print([line[:110] for line in r.stderr.decode().splitlines() if line.startswith(('    at ','ssh:','TypeError','ReferenceError','file:///'))]);raise SystemExit(1)
data=json.loads(r.stdout)
(D/'details.json').write_text(json.dumps(data,indent=2))
for k,v in data.items():
 print(k,{i:j for i,j in v.items() if i in ['steps','actions','tools','why','stepTypes']})

