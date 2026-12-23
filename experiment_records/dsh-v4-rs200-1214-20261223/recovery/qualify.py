"""Narrow recovery policy for the delayed empty RelayCore HTTP 400 only."""
from datetime import datetime
import json

MESSAGE='HTTP 400 Invalid request. Check the model, parameters and account permissions.'
def eligible(r):
    if not (r.get('event')=='error' and r.get('posted') and r.get('http')==400
            and r.get('request_id') and r.get('unknown') and r.get('provider')=='RelayCore'
            and r.get('requested')=='deepseek-v4.1-flash-1214' and not r.get('stream')
            and r.get('error','').split('（',1)[0].strip()==MESSAGE
            and r.get('charge')==r.get('reserve') and not any(r.get(k) for k in
              ('completion_id','returned','usage','tokens','reply_sha','toolnames'))):return False
    delay=(datetime.fromisoformat(r['finished'])-datetime.fromisoformat(r['started'])).total_seconds()
    return 145 <= delay <= 165

def classify(d,plan,jobid):
    if any((d/n).exists() for n in ('solved.json','assessment-error.json','official.json')):return None
    def read(n):return json.loads((d/n).read_bytes())
    if not all((d/n).is_file() for n in ('interruption.json','physical.jsonl','meter.json','ready.json')):return None
    note=read('interruption.json');meter=read('meter.json')
    if note.get('hold') or note['stage']!='solve' or not meter.get('failed') or meter.get('limit'):return None
    rows=[json.loads(l) for l in (d/'physical.jsonl').read_bytes().splitlines()]
    if not rows or not eligible(rows[-1]):return None
    if len(rows)!=2*meter['physical']:return None
    seen=set()
    for i in range(0,len(rows),2):
        o,r=rows[i:i+2]
        if (o['event']!='start' or r['event']!=('error' if i+2==len(rows) else 'ok') or r['uid'] in seen
            or r['plan']!=plan or r['trial']!=jobid or r['physical']!=i//2+1
            or any(o[k]!=r[k] for k in ('uid','body_sha','physical','plan','trial','arm','temperature'))):return None
        seen.add(r['uid'])
    if read('audit/provider-stop.json')['reason']!=rows[-1]['error']:return None
    return dict(uid=rows[-1]['uid'],request_id=rows[-1]['request_id'],reserve=rows[-1]['reserve'],
                sandbox=read('ready.json')['sandbox'])
