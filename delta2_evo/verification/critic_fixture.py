"""Real DSH + isolated reviewer, scripted local Responses frames, zero API access.
Run only in a disposable fixture outside the study.
"""
import contextlib,json,os,socketserver,tempfile,threading,uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler
from unittest.mock import patch
from ..deployment import launch
from ..datasets.host import bind,isolated,image_id
from ..deployment.gate import MODEL

class Fixture(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        body=self.rfile.read(int(self.headers['content-length']))
        if self.path=='/settle':
            self.send_response(200);self.end_headers();return
        self.server.count+=1
        if self.server.count>11:
            self.send_error(503);return
        text=json.dumps(json.loads(body)['input'])
        common=dict(decision='revise',requirements=[],gaps=[],new_gaps=[],gap_updates=[],checks=[])
        msg="I have finished."
        if 'actual_check_observations' in text:
            import re
            ids=re.findall(r'\bE\d+\b',text)
            if self.server.correct:
                pair=['E1','E3' if self.server.repair else 'E2']
                assert set(pair).issubset(ids)
                common.update(decision='accept',requirement_refs=['Q1'],requirement_evidence=[
                    dict(requirement_ref='Q1',evidence_ids=pair,
                         reason='Present for a member and empty for no members, ruling out a constant result.')])
            else:
                common['counterexample']=dict(evidence_id=ids[-1] if ids else 'E1',requirement_ref='Q1',
                    field='stdout',quote='wrong',reason='Empty input violates the required behavior')
            msg=json.dumps(common)
        elif 'plan_checks' in text:
            common['checks']=[dict(arguments=dict(command='python -c "import sample; print(sample.call([]))"',description='Check empty input'),
                stdout_contains=['empty'],gap_ids=[],gap_refs=[],requirement_refs=['Q1'],
                provenance=dict(author='critic',kind='independent_derivation',expected_rule='Empty input returns empty',
                sources=[dict(kind='task',requirement_ref='Q1')],independence='A public edge case independent of implementation',
                derivation='The provided empty list has no members, so the stated empty case applies.'))]
            probe=common['checks'][0]
            probe['contrast']=dict(risk='Always returns the ordinary value',variation='Zero members',
                                   probe='call([])',oracle='Public empty result')
            common['checks'].insert(0,dict(probe,arguments=dict(
                command='python -c "import sample; print(sample.call([1]))"',description='Check nonempty input'),
                contrast=None, stdout_contains=['present'],provenance=dict(probe['provenance'],
                expected_rule='Nonempty returns present',derivation='One member makes the list nonempty.')))
            if self.server.repair and not self.server.attempted:
                self.server.attempted=True
                probe['arguments']['command']='python -c "from sample import absent; print(absent([]))"'
                probe['contrast']['probe']='absent([])'
            msg=json.dumps(common)
        print('fixture request',self.server.count,msg[:70],flush=True)
        response=dict(model=MODEL,id='resp_'+uuid.uuid4().hex,status='completed',
                      usage=dict(input_tokens=20,output_tokens=2,total_tokens=22))
        part=dict(type='output_text',text=msg,annotations=[])
        item=dict(type='message',role='assistant',status='completed',id='msg_'+uuid.uuid4().hex,content=[part])
        events=[dict(type='response.created',response=dict(id=response['id'],model=MODEL)),
                dict(type='response.output_item.added',output_index=0,item=dict(item,content=[],status='in_progress')),
                dict(type='response.content_part.added',output_index=0,content_index=0,part=dict(part,text='')),
                dict(type='response.output_text.delta',output_index=0,content_index=0,delta=msg),
                dict(type='response.output_item.done',output_index=0,item=item),
                dict(type='response.completed',response=dict(response,output=[item]))]
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.end_headers()
        for e in events:self.wfile.write(('data: '+json.dumps(e)+'\n\n').encode())

@contextlib.contextmanager
def local(job,policy,out,offline,*,correct,repair):
    # Reserved TEST-NET address, passed exclusively to the local mock.
    from datetime import datetime,timezone
    from ..deployment.gate import HOST,ENDPOINT
    peer='192.0.2.1'
    proof=dict(utc=datetime.now(timezone.utc).isoformat(),host=HOST,peer=peer,endpoint=ENDPOINT,
        tls='TLSv1.3',http_head=404,fallback=False,origins=[dict(country='CN',city='Guangzhou',source=s)
        for s in (f'https://ipinfo.io/{peer}/json',f'https://ipwho.is/{peer}')])
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        root=Path(tmp)
        (root/'config.json').write_text(json.dumps(dict(job=job,ingress=proof)))
        (root/'policy.json').write_bytes(policy.read_bytes())
        with socketserver.UnixStreamServer(str(root/'gate.sock'),Fixture) as server:
            server.count=0
            server.correct=correct
            server.repair=repair
            server.attempted=False
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:yield root
            finally:server.shutdown();thread.join()

def run(correct,repair=False):
    os.umask(0o077)
    job=next(j for j in json.loads(Path('study/pending.json').read_bytes()) if j['benchmark']=='swegym')
    root=Path(tempfile.mkdtemp(prefix='offline-critic-',dir=Path.cwd()))
    work=root/'work';work.mkdir()
    (work/'EVO_TASK.md').write_text('The function sample.call must return empty for an empty list and present otherwise.')
    empty='empty' if correct else 'wrong'
    (work/'sample.py').write_text(f'def call(values): return "present" if values else "{empty}"\n')
    spec=dict(image=image_id('sweb.eval.x86_64.dask__dask-10750:latest'),workspace='/testbed',
        environment=dict(HLD_PLANNER_PROTOCOL='3',DELTA2_TASK_ID=job['task'],DELTA2_VALIDATION_ID=job['experiment'],KZ_APPWORLD='0'),
        dockerArgs=[*isolated(),'--network','none',*bind(work,'/testbed',False),'-w','/testbed'])
    print(root,flush=True)
    audit=root/'audit';audit.mkdir()
    from functools import partial
    with patch.object(launch,'gate',partial(local,correct=correct,repair=repair)):
        launch.solve(job=job,spec=spec,directory=audit,evo_policy=Path('study/policies')/(job['policyId']+'.json'))
    events=[json.loads(s) for s in next((audit/'kz').glob('*.jsonl')).read_bytes().splitlines()]
    print([e['event'] for e in events if 'critic' in e['event']])
    assert [e['passed'] for e in events if e['event']=='critic_check_result' and e['executed'] and e['exact'] and e['exit']==0][:2]==[True,correct]
    assert any(e['event']=='critic_review' and e['accepted'] for e in events)==correct
    assert any(e['event']=='critic_contrast_result' and e['paired'] for e in events)==correct
    assert any(e['event']=='critic_counterexample_returned' for e in events)!=correct
    if repair:
        assert [e['evidence'] for e in events if e['event']=='critic_check_retained']==['E1']
        assert sum(e['event']=='critic_check_result' for e in events)==3
        print('CRITIC_PROBE_REPAIR_OK')
    else:
        print('CRITIC_ACCEPT_OK' if correct else 'CRITIC_FEEDBACK_OK')
if __name__=='__main__':
    run(False)
    run(True)
    run(True,repair=True)
