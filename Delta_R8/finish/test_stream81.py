"""Exercise the deployed worker, local socket and admission queue with zero upstream traffic."""
import os,tempfile,json,subprocess,time,threading,socket,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
from engine import ROOT,gate,lines,read,make,digest,save
import stream81

JS="""
import {socketTransport} from './worker.mjs';
import {createResponsesGuard,gptRequestScope} from './infra/pair-responses.mjs';
import {readFileSync} from 'node:fs';
const [dir,sock,mode]=process.argv.slice(1);
const ingress=JSON.parse(readFileSync(dir+'/ingress.json'));
const {budget,proxy}=socketTransport(ingress,sock);
const run=createResponsesGuard({directory:dir,experiment:'offline',task:'offline',arm:'child',
  key:'mock',ingress,budget,proxy,idleMs:240});
const init={method:'POST',headers:{Authorization:'Bearer mock'},
  body:JSON.stringify({model:'gpt-6.2-sol',stream:true,max_output_tokens:1024,
       tools:[{type:'function',name:'offline'}]})};
if(mode==='cancel')init.signal=AbortSignal.timeout(130);
try{
  const r=await gptRequestScope.run({role:'solver',number:1},()=>run(ingress.endpoint,init));
  await r.text();console.log('ok');
}catch(e){console.log('error',e.message);}
"""

class Reply:
    status=200
    def __init__(self,mode):
        self.mode=mode
        self.sent=False
    def getheader(self,k):
        return {'content-type':'text/event-stream','x-request-id':'mock-gate'}.get(k)
    def read1(self,n):
        if self.sent:
            if self.mode=='drop':raise TimeoutError()
            return b''
        self.sent=True
        if self.mode=='stall':time.sleep(.55)
        if self.mode=='drop':return b'data: {"type":"response.created","response":{"model":"gpt-6.2-sol","id":"test"}}\n\n'
        return b'data: {"type":"response.completed","response":{"model":"gpt-6.2-sol","id":"test","status":"completed","output":[{"type":"message","role":"assistant","content":[{"type":"output_text","text":"test"}]}],"usage":{"input_tokens":5,"output_tokens":2,"total_tokens":7}}}\n\n'
    def close(self):pass

class FakeConnection:
    def __init__(self,mode):
        self.sock=self
        self.mode=mode
        self.count=0
    def getpeername(self):return (gate.PEER,443)
    def setsockopt(self,*args):pass
    def request(self,*args,**kwargs):self.count+=1
    def getresponse(self):return Reply(self.mode)
    def close(self):pass

class StreamTest(unittest.TestCase):
    def check_mode(self,mode):
        stream81.install()
        case=read('validation81-cases.json')['cases'][0]
        job=make(case['row'],'child',digest(['offline',mode]),case['policy'])
        ingress=read('validation81-route.json')
        ingress['utc']=datetime.now(timezone.utc).isoformat()
        fake=FakeConnection(mode)
        with tempfile.TemporaryDirectory(dir=ROOT) as dn:
            d=Path(dn)
            stream81.overlay(job,d)
            stream81.replace_once(d/'worker.mjs',"import {installSolver} from '../host/pair-loader.mjs';",'')
            a=d/'audit';a.mkdir()
            cred=d/'.config/hld-benchmark-credentials';cred.mkdir(parents=True)
            (cred/'relaycore-gpt-ab40.key').write_text('fake-only-ab40')
            if mode in ('queue','cancel'):
                gate.SLOTS.live=4
                def unblock():
                    for i in range(300):
                        if gate.SLOTS.wait:break
                        time.sleep(.01)
                    time.sleep(.55)
                    with gate.SLOTS.mutex:
                        gate.SLOTS.live=0
                        gate.SLOTS.mutex.notify_all()
                thread=threading.Thread(target=unblock);thread.start()
            with patch.object(gate,'verify',return_value=ingress),patch.object(stream81,'CONNECT',return_value=fake),\
                 patch.object(Path,'home',return_value=d):
                try:
                    with gate.gate(job,d/'policy.json',a) as sock:
                        res=subprocess.run([str(ROOT/'assets/node/bin/node'),'--input-type=module','-e',JS,
                            str(a),str(sock/'gate.sock'),mode],cwd=d,capture_output=True,text=True,timeout=10)
                        if mode in ('queue','cancel'):thread.join(5)
                except RuntimeError as e:
                    if str(e)!='incomplete model ledger' or mode=='queue':raise
            self.assertEqual(res.returncode,0,res.stderr)
            events=lines(a/'provider-events.jsonl')
            log=lines(a/'host-ledger.jsonl')
            self.assertEqual(fake.count,int(mode!='cancel'))
            self.assertEqual(sum(e['event']=='request' for e in events),1)
            self.assertEqual(sum(e['event']=='release' for e in events),int(mode=='queue'),res.stdout)
            if mode=='queue':
                self.assertEqual([e['event'] for e in log],['reserved','headers','terminal','settled'])
                self.assertGreater(lines(a/'local-admission.jsonl')[0]['wait_ms'],500)
                self.assertGreater(gate.SLOTS.excluded(a),.5)
                self.assertLess(next(e['max_idle_ms'] for e in events if e['event']=='response'),240)
            else:
                self.assertEqual(log[-1]['event'],'reconciliation_required')
                self.assertFalse(events[-1]['output_delivered'])
                if mode=='stall':
                    self.assertIn('gpt_stream_idle_timeout',res.stdout)
                    self.assertEqual(log[-1]['usage']['input_tokens'],5)
                if mode=='drop':self.assertIn('read_error',[e['phase'] for e in lines(a/'transport81.jsonl')])
    def test_queue(self):self.check_mode('queue')
    def test_cancel(self):self.check_mode('cancel')
    def test_incomplete_sse(self):self.check_mode('drop')
    def test_late_receipt(self):self.check_mode('stall')

if __name__=='__main__':unittest.main(verbosity=2)
