"""Collect small20 tool traces. No model calls, modifications of original logs or benchmark execution."""
import tarfile,subprocess,sys,gzip,os,hashlib,json
from pathlib import Path
from extract_tools import collect, compact, digest
from collections import Counter

here=Path(__file__).resolve().parent
experiments=here.parents[1]
sources=experiments/'longcli-comparison-20261009/behavioral-audit.json'
dsh=experiments/'longcli-dsh20-byte-context-repair-20261006/received'
methods=('dsh','recuris_frozen','taco','lats')
hosts=dict(college=['-J','jumpServer','research-host-2'],cube=['cubestudio_container'])

def run(site,specs):
    if site=='local':
        return [collect(x) for x in specs]
    body=(here/'extract_tools.py').read_bytes()+b'\nemit('+repr(specs).encode()+b')\n'
    cmd=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12']+hosts[site]+['python3 -B -']
    proc=subprocess.run(cmd,input=body,stdout=subprocess.PIPE,check=True,timeout=180)
    return [json.loads(line) for line in gzip.decompress(proc.stdout).splitlines()]

def public_tasks():
    tasks,manuals={},{}
    for p in sorted(dsh.glob('dsh--*')):
        t=p.name.split('--')[1]
        with tarfile.open(p/'final-source.tar.gz') as tf:
            obj=tf.getmember('INSTRUCTION.md')
            assert obj.isfile()
            tasks[t]=tf.extractfile(obj).read().decode()
            if t.startswith(('cmu','ap1400')):
                target='project'+t[-1]+'.md' if t.startswith('cmu') else 'README.md'
                docs={x.name:tf.extractfile(x).read().decode() for x in tf if x.isfile() and x.name.endswith('/'+target) and x.name.startswith(('cmu15_445/project-tutorial/','ap1400_2_hw/'))}
                manuals[t]='\n\n'.join('# '+key+'\n\n'+val for key,val in docs.items())
    assert len(tasks)==20 and len(manuals)==5
    for name,content in [('tasks',tasks),('manuals',manuals)]:
        (here/(name+'.json')).write_text(json.dumps(content,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def main():
    public_tasks()
    groups={g['method']:g for g in json.loads(sources.read_bytes())['groups'] if g['budget']=='small' and g['method'] in methods}
    specs={k:[] for k in ['local','cube','college']}
    for method in methods:
        for task in groups[method]['tasks']:
            source,=task['source_files']
            site,folder=task['audit_site'],task['source_folder']
            sha=source.get('manifest_sha256',source.get('sha256'))
            if method=='dsh':
                local=dsh/Path(folder).name
                if (local/'events.jsonl').is_file():site='local';folder=str(local)
            specs[site].append(dict(method=method,task=task['task'],root=folder,local=site=='local',expected=sha,n=task['captured']))
    results=[]
    for site,items in specs.items():
        print(site,len(items),flush=True)
        entries=run(site,items)
        assert len(items)==len(entries)
        results.extend(entries)
    assert len(results)==len({(r['task'],r['method']) for r in results})==80
    assert sum(len(x['steps']) for x in results)==15717
    results.sort(key=lambda r:(r['task'],r['method']))
    with (here/'traces.jsonl').open('wb') as f:
        for row in results:
            f.write(compact(row)+b'\n')
    print(Counter(r['method'] for r in results))
    print('trace checked',digest((here/'traces.jsonl').read_bytes()))
if __name__=='__main__':main()
