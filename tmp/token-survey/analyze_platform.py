from pathlib import Path
import csv, io, json, zipfile, collections, hashlib, shutil
from decimal import Decimal as D

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
DOWNLOAD=Path('C:/Users/54177/Downloads')
rows=[]; costs=[]; provenance=[]
for period in ['2026-09-01_2026-09-30','2026-10-01_2026-10-22']:
    p=DOWNLOAD/f'usage_data_{period}.zip'
    shutil.copy2(p, OUT/p.name)
    provenance.append({'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    with zipfile.ZipFile(p) as z:
        for n in z.namelist():
            rr=list(csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig').replace('\r\r\n','\n'))))
            for r in rr:
                r.pop('user_id',None); r.pop('api_key',None)
                r['source']=n
            (costs if n.startswith('cost') else rows).extend(rr)

def agg(rs):
    a=collections.Counter(); price=D(0)
    for r in rs:
        a[r['type']]+=int(r['amount'])
        if r['price']:price+=D(r['price'])*int(r['amount'])
    return dict(requests=a['request_count'],hit=a['input_cache_hit_tokens'],miss=a['input_cache_miss_tokens'],output=a['output_tokens'],tokens=sum(v for k,v in a.items() if k!='request_count'),cost=str(price))

def group(field, rs=rows):
    keys=sorted(set(r[field] for r in rs))
    return {k:agg([r for r in rs if r[field]==k]) for k in keys}

for r in rows:
    r['date']=r['start_time_iso'][:10]
    r['month']=r['date'][:7]
    if r['type']=='request_count':r['period']='unsplit'
    else:
        peak={'deepseek-v4-flash':{'input_cache_hit_tokens':D('.0000001'),'input_cache_miss_tokens':D('.000003'),'output_tokens':D('.000009')},'deepseek-flash':{'input_cache_hit_tokens':D('.00000004'),'input_cache_miss_tokens':D('.000002'),'output_tokens':D('.000008')}}[r['model']][r['type']]
        assert D(r['price']) in (peak,peak/2)
        r['period']='peak' if D(r['price'])==peak else 'offpeak'
        r['computed_cost']=str(D(r['price'])*int(r['amount']))

daily=group('date')
for date,a in daily.items():
    rr=[r for r in rows if r['date']==date]
    a['peak']=agg([r for r in rr if r['period']=='peak'])
    a['offpeak']=agg([r for r in rr if r['period']=='offpeak'])
    a['models']=sorted(set(r['model'] for r in rr))
    billed=sum((D(r['cost']) for r in costs if r['start_time_iso'][:10]==date),D(0))
    assert billed==D(a['cost']),(date,billed,a['cost'])

report={'total':agg(rows),'monthly':group('month'),'models':group('model'),'periods':group('period'),'daily':daily,'keys':group('api_key_name'),'provenance':provenance,'rate_rows':[]}
for model in report['models']:
    rr=[r for r in rows if r['model']==model]
    report['models'][model]['first']=min(r['date'] for r in rr)
    report['models'][model]['last']=max(r['date'] for r in rr)
    report['models'][model]['peak']=agg([r for r in rr if r['period']=='peak'])
    report['models'][model]['offpeak']=agg([r for r in rr if r['period']=='offpeak'])
for model,typ,price in sorted(set((r['model'],r['type'],r['price']) for r in rows if r['price'])):
    rr=[r for r in rows if (r['model'],r['type'],r['price'])==(model,typ,price)]
    report['rate_rows'].append({'model':model,'type':typ,'price_per_million':str(D(price)*1000000),'amount':sum(int(r['amount']) for r in rr),'period':rr[0]['period'],'first':min(r['date'] for r in rr),'last':max(r['date'] for r in rr)})
report['billed']=str(sum(D(r['cost']) for r in costs))
assert D(report['billed'])==D(report['total']['cost'])
assert report['total']['requests']==310611
assert report['total']['tokens']==8025039904
(OUT/'platform_analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
(OUT/'platform_rows_sanitized.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in report.items() if k not in ['daily','provenance']},ensure_ascii=False,indent=2))
print('DAILY')
for date,a in daily.items():print(date,a['requests'],a['tokens'],a['cost'],a['peak']['tokens'],a['offpeak']['tokens'])
