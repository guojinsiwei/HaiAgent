"""Integration check on the actual archived inputs, with no API and no command execution."""
import tempfile
from unittest.mock import patch
from collections import Counter
import delta_recover as r
from delta_results import proposals
from delta_common import *
from test_delta_solve import Client as Fake, Sandbox
from delta_pair_report import summarize
def replay():
    out={}
    for arm in ('fixed','ead','rb'):
        cnt=Counter();commands=Counter();n=0;nd=0
        for t in r.p['tasks']:
            folder=solved(arm,t);messages=read(folder/'transcript.json')
            steps=[]
            for x in map(json.loads,(folder/'events.jsonl').read_bytes().splitlines()):
                if x['type']!='tool' or x['index']>=5:continue
                receipt=messages[3+2*x['index']]['content']
                raw=x['output']
                visible=raw if raw in receipt else receipt+'\n[truncated]'
                steps.append(dict(command=x['command'],output=visible,returncode=x['returncode']))
                commands[x['command'].lstrip().split()[0]]+=1
            if len(messages)<12:continue
            v=node_call('delta_prefix.mjs',dict(task=ITEMS[t]['goal'],steps=steps,history=messages[:12],scheduled=False))
            cnt[v['count']]+=1;n+=len(steps);nd+=int(v['natural'])
            if arm=='fixed':assert v['count']==r.probe.previews[t,5]['count']
        out[arm]=dict(first_five_tools=n,qualifying_per_task=dict(cnt),natural=nd,leading_commands=commands.most_common(6))
    return out
def ask(self,msg,t,index,role,limit,**kw):
    if role=='semantic_planner':return Fake().ask(msg,t,index,role,limit)
    if role=='probe':return chr(96)*3+'bash\nls\n'+chr(96)*3
    assert role in ('twins_early','twins_reveal')
    return 'ABC'
def offline():
    r.prepare()
    counts=replay()
    with tempfile.TemporaryDirectory() as d,patch.object(r.transport.PairedClient,'ask',ask):
        root=P(d)/'confirmed';r.B=root
        r.pair.D=root/'pair2';r.probe.D=root/'proposals';r.full.D=root/'full'
        import delta_common
        delta_common.DROOT=P(d)
        r.bind(r.p['config'])
        for j in r.pair.design['spec']['jobs'][:8]:
            r.pair.trial(j)
        report=summarize(r.pair.D)
        assert report['early']['used_blocks']==2
        for j in r.probe.design['spec']['jobs'][:8]:
            r.probe.trial(j)
        result=proposals(r.probe.D,True)
        assert result['completed_draw_blocks']==8 and result['0']['valid']['n']==result['5']['valid']['n']==1
        with patch.object(r.full,'run',lambda *args,**kw:run_fake(*args)),patch.object(r.full,'mark',lambda *args:None):
            t=r.p['tasks'][0]
            r.full.trial(t)
            assert read(r.full.D/t/'attempt-01'/'solved.json')['roles']['semantic_planner']==1
    print('Offline only. Replayed eligibility:',counts)
    save(ROOT/'delta01'/'prefix-eligibility.json',dict(at=now(),counts=counts,source=r.p['id'],assessment='First five original decisions scored for observation eligibility only; commands never re-executed. No inference of actual Delta behavior.'))
def run_fake(*args):
    return r.full.run_orig(*args,client_cls=Fake,world_cls=Sandbox)
if __name__=='__main__':
    os.umask(0o077)
    r.full.run_orig=r.full.run
    with patch.object(wire.route,'connect',side_effect=AssertionError('network disallowed')):
        offline()

