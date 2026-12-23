from pathlib import Path
import json,csv,collections,random,sys
H=Path(__file__).resolve().parent
def raw(tag):return json.loads((H.parent/'receipts'/f'semantic-snapshot-{tag}.json').read_bytes())
def make(tag):
    data=raw(tag)
    out=H/tag
    out.mkdir(exist_ok=True)
    jobs=json.loads((H.parent/'receipts/campaign.json').read_bytes())['schedule']
    tasks=list(dict.fromkeys(j['task']for j in jobs))
    r=random.Random(7842)
    key={}
    for k,task in enumerate(tasks,1):
        arms=['ead','delta_v4'];r.shuffle(arms)
        for row in data['rows']:
            if row['task']!=task:continue
            label=f'{k:02}'+('X' if arms[0]==row['arm']else 'Y')
            key[label]=row['id']
            lines=[]
            for s in row['steps']:
                for a in s['actions']:
                    arg=json.loads(a['code']) if '[...]' not in a['code'] and '[redacted]' not in a['code'] and a['code'].startswith('{') else a['code']
                    if isinstance(arg,dict):arg=' '.join(str(v)for k,v in arg.items()if k!='description')
                    lines.append([a['id'],s['i'],a['name'],str(arg),a['status'],a['out']])
            (out/(label+'.json')).write_text(json.dumps(lines,ensure_ascii=False),encoding='utf-8')
            print(label,task[:39],len(lines))
    (out/'key.json').write_text(json.dumps(key))
if __name__=='__main__':make(sys.argv[1])

