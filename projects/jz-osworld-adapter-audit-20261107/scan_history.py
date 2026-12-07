"""Read-only historical response inventory; never load credentials/screenshots."""
import collections, hashlib, json, os, pathlib, re, sys, time
BASE=pathlib.Path('/data/share/lizh639')
OUT=BASE/'jz-live-validation-20261104/osworld-six-qwen-20261107/maintenance/historical-adapter-audit'
SKIP={'node_modules','.git','.venv','venv','site-packages','env-cache','assets','datasets','vm',
      'evaluation_examples','evaluation_cache','cache','__pycache__','asset-environment','environments',
      'runtime','historical-adapter-audit'}
OUT.mkdir(exist_ok=True)
inventory=[];configs={};errors=[]
for root,dirs,files in os.walk(BASE):
    dirs[:]=[d for d in dirs if d not in SKIP and not d.startswith(('.', 'runtime','miniwob'))]
    if 'run-config.json' in files:
        try:configs[pathlib.Path(root)]=json.loads((pathlib.Path(root)/'run-config.json').read_bytes()).get('benchmark')
        except Exception as e:errors.append({'path':str(root),'error':str(e)[:100]})
    if 'model-responses.jsonl' in files:inventory.append(pathlib.Path(root)/'model-responses.jsonl')
counts=collections.Counter();roles=collections.Counter();forms=collections.Counter();roots=collections.Counter()
seen=set();cases={};included=[];unclassified=[]
def add(kind,raw,source,role):
    identity=hashlib.sha256(json.dumps([kind,raw],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if identity not in cases:cases[identity]={'id':identity,'kind':kind,'raw':raw,'role':role,'source':source,'occurrences':0}
    cases[identity]['occurrences']+=1
for p in inventory:
    benchmark=next((configs[a] for a in p.parents if a in configs),None)
    is_osworld=benchmark=='osworld' or 'osworld' in str(p).lower()
    if benchmark and benchmark!='osworld':is_osworld=False
    if not is_osworld:
        unclassified.append({'path':str(p),'benchmark':benchmark});continue
    included.append(str(p));roots[p.relative_to(BASE).parts[0]]+=1
    with p.open(errors='replace') as f:
        for line_number,line in enumerate(f,1):
            counts['lines']+=1
            try:r=json.loads(line)
            except Exception:counts['invalid_log_lines']+=1;continue
            role=r.get('role','unknown')
            for choice in r.get('choices',[]):
                content=choice.get('message',{}).get('content')
                if not isinstance(content,str):counts['nontext_contents']+=1;continue
                fingerprint=hashlib.sha256(json.dumps([r.get('logical_request_id'),role,content],ensure_ascii=False).encode()).hexdigest()
                if fingerprint in seen:counts['duplicate_copies']+=1;continue
                seen.add(fingerprint);counts['unique_responses']+=1;roles[role]+=1
                source={'path':str(p),'line':line_number,'logical_request_id':r.get('logical_request_id')}
                txt=content.strip()
                if txt.startswith('```json') and txt.endswith('```'):txt=txt[7:-3].strip()
                try:value=json.loads(txt)
                except Exception:value=None
                if isinstance(value,dict) and isinstance(value.get('action'),dict):
                    action=value['action'];forms[str(action.get('type',action.get('action_type')))+' '+','.join(sorted(action))]+=1
                    add('typed_action',value,source,role)
                elif isinstance(value,dict) and 'action_type' in value and role=='solver':
                    forms['official_action_type '+str(value['action_type'])]+=1;add('typed_action',{'action':value},source,role)
                elif isinstance(value,dict) and role=='planner' and ('steps' in value or 'hypo' in value):add('additive_plan',value,source,role)
                elif role=='solver':
                    blocks=re.findall(r'```(?:python|py)?[ \t]*\n(.*?)```',content,re.S)
                    if blocks:
                        for code in blocks:add('native_code',code.strip(),source,role)
                    elif txt in ('WAIT','DONE','FAIL'):counts['native_terminal']+=1
                    else:counts['unparsed_solver']+=1;add('unparsed_solver',content,source,role)
summary={'completed_at':time.time(),'scope':'existing OSWorld response logs identifiable by path or nearest run-config benchmark; runtime/dependencies/assets excluded',
 'inventory_files':len(inventory),'osworld_files':len(included),'excluded_or_unclassified':len(unclassified),'counts':counts,'roles':roles,'typed_forms':forms,'roots':roots,'unique_cases':len(cases),'errors':errors}
(OUT/'summary.json').write_text(json.dumps(summary,indent=2))
(OUT/'inventory.json').write_text(json.dumps({'included':included,'excluded_or_unclassified':unclassified},indent=2))
with (OUT/'cases.jsonl').open('w') as f:
    for case in cases.values():f.write(json.dumps(case,ensure_ascii=False)+'\n')
print(json.dumps(summary),flush=True)
