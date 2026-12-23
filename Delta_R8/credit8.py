"""Wait for a real top-up on the same account. GET only. No model health probes."""
import time, contextlib, os, json, fcntl, sys
from pathlib import Path
from engine import ROOT, gate, read, save, digest, check
from plan8 import ready

def unchanged():
    rec=read('previous.json')
    check(digest(rec)=='aa503197591617f4c0e9abf7b140d8b33435b46842805f8f838ba2a16652f91c','retry lineage')
    old=Path(rec['original'])
    check(ROOT==old.with_name('delta-r8-retry1-20261216'),'root')
    check(not any((d/k).exists() for d in (ROOT,old) for k in ('STOP','USER-STOP')),'operator stop')
    check(not (ROOT/'HOLD').exists() and not (ROOT/'campaign.json').exists(),'closed')
    check(all(digest(read(old/name))==rec[k] for name,k in [('campaign.json','campaign'),('HOLD','hold'),
          ('progress.json','progress')]),'old controller changed')
    ready()
    return rec

def sufficient(data,floor):
    amount=data.get('remaining')
    return (data.get('unit')=='USD' and data.get('isValid') is True and
        type(amount) in (int,float) and floor<amount<float('inf') and
        type(data.get('balance')) in (int,float) and floor<data['balance']<float('inf'))

def credit():
    rec=unchanged()
    route=gate.verify()
    check(not route['fallback'] and route['peer']==gate.PEER,'unverified ingress')
    with contextlib.closing(gate.connect()) as conn:
        key=(Path.home()/'.config/hld-benchmark-credentials/relaycore-gpt-ab40.key').read_text().strip()
        check(key.endswith('ab40'),'credential')
        conn.request('GET','/v1/usage',headers={'Authorization':'Bearer '+key,'Accept':'application/json'})
        response=conn.getresponse()
        check(response.status==200 and 'json' in response.getheader('Content-Type',''),'usage unavailable')
        data=json.loads(response.read())
    ok=sufficient(data,rec['balance_at_stop'])
    save('balance-check.json',dict(time=time.time(),increased=ok,unit='USD',
        remaining=data.get('remaining') if type(data.get('remaining')) in (int,float) else None,
        peer=route['peer'],paid=0))
    return ok

def admit():
    check(credit(),'account not yet funded')

def wait_once():
    import run8
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        unchanged()
        end=time.time()+86400
        while time.time()<end:
            unchanged()
            state='waiting_for_topup'
            try:
                funded=credit()
            except Exception as err:
                state='usage_unavailable_'+type(err).__name__
                funded=False
            save('standby.json',dict(status='starting' if funded else state,until=end,
                pid=os.getpid(),time=time.time(),model_requests=0))
            if funded:
                run8.run('start')
                return
            time.sleep(min(300,max(0,end-time.time())))
        save('standby.json',dict(status='expired',time=time.time(),until=end))

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['wait']:wait_once()
    elif sys.argv[1:]==['check']:print('increased',credit())
    else:raise ValueError('use check or wait')
