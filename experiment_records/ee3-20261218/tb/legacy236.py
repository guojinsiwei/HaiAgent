"""Read only the historical TB2 pair campaign, with identical redaction & receipt extraction."""
from collect import program,out,subprocess,gzip,json,Counter
s=program.replace('BASE',repr('/mnt/sdb/home/lizh639')).replace("if not d.is_dir() or 'swe'", """if not d.name.startswith(('tb2-delta-recuris-paired36','tb2-ds89-six','tb2-ds-fresh-repair','tb2-rcds-recuris-fill89')):continue
 if not d.is_dir() or 'swe'""")
s=s.replace("requested=[[*k,v]","model_aliases=dict(collections.Counter(e['model'] for e in ev(live/'route.jsonl') if e.get('model'))),requested=[[*k,v]")
cmd=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','research-host-2','python3 -B -']
buf=subprocess.run(cmd,input=s.encode(),stdout=subprocess.PIPE,check=True,timeout=180).stdout
ds=json.loads(gzip.decompress(buf));print(Counter((r['batch'],r['method'],r['config']['limits']['estimatePeakCny']) for r in ds['rows']))
print('excluded',Counter(x[-1].split(':')[0] for x in ds['rejected']))
(out/'archive236.json.gz').write_bytes(buf)
