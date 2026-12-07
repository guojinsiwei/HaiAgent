#!/usr/bin/env python3
"""Offline A/B of request text bytes and image blocks; no token-cost claims."""
import argparse
import base64
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def worker(source):
    lock=json.loads((source/'source-lock.json').read_text(encoding='utf-8'))
    actual={name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in lock['source_files']}
    source_hash=hashlib.sha256(json.dumps(actual,sort_keys=True).encode()).hexdigest()
    if actual!=lock['source_files'] or source_hash!=lock['source_sha256']:
        raise ValueError('source lock does not match actual benchmark code: '+str(source))
    sys.path[:0]=[str(source),str(source/'tests')]
    from additive.agent import MinimalGUIAgent
    from additive.config import make_config
    from additive.evolution import LearningFunction, Registry
    from additive.prompting import expand_context
    # Any unexpected live network attempt fails this offline measurement.
    import socket
    def forbidden(*args,**kwargs):raise RuntimeError('offline comparison forbids network')
    socket.socket.connect=forbidden;socket.create_connection=forbidden
    def route():return dict(hypothesis='edit visible sheet',steps=['select target','enter value'],
                            progress_signal='cell shows requested value',abandon_when='sheet missing')
    class Client:
        live=False
        def __init__(self,replies=None):self.calls=[];self.replies=iter(replies) if replies else None
        def complete(self,role,messages):
            self.calls.append((role,copy.deepcopy(messages)))
            if self.replies is not None:return copy.deepcopy(next(self.replies))
            if role=='solver':return {'action':{'type':'wait'},'route_verdict':'progress','route':route()}
            if role=='converter':return {'app':'spreadsheet','surface':'sheet','facts':['cell visible'],'unknowns':[]}
            if role=='planner':return route()
            if role=='monitor':return {'verdict':'progress','reason':'current cell is visible'}
            if role=='remember':return {'records':[]}
            return {'decision':'no_change','reason':'offline comparison makes no quality claim'}
    def stats(client,traces=()):
        text=0;images=0;per_request=[];per_role={};decoded_requests=[];all_user_requests=[]
        for role,messages in client.calls:
            request_bytes=0;decoded_payloads=[];all_user_parts=[]
            for message_index,message in enumerate(messages):
                content=message.get('content')
                if isinstance(content,str):
                    request_bytes+=len(content.encode('utf-8'))
                    if message.get('role')=='user':
                        try:
                            decoded=expand_context(json.loads(content));decoded_payloads.append(decoded)
                            all_user_parts.append([message_index,None,'json',decoded])
                        except json.JSONDecodeError:all_user_parts.append([message_index,None,'text',content])
                elif isinstance(content,list):
                    for part_index,part in enumerate(content):
                        if part.get('type')=='text':
                            request_bytes+=len(part['text'].encode('utf-8'))
                            if message.get('role')=='user':
                                try:
                                    decoded=expand_context(json.loads(part['text']));decoded_payloads.append(decoded)
                                    all_user_parts.append([message_index,part_index,'json',decoded])
                                except json.JSONDecodeError:all_user_parts.append([message_index,part_index,'text',part['text']])
                        elif part.get('type')=='image_url':
                            images+=1
                            if message.get('role')=='user':all_user_parts.append([message_index,part_index,'image',part])
            text+=request_bytes;per_request.append(request_bytes)
            per_role[role]=per_role.get(role,0)+request_bytes
            decoded_requests.append(hashlib.sha256(json.dumps(decoded_payloads,sort_keys=True,ensure_ascii=False).encode()).hexdigest())
            all_user_requests.append(hashlib.sha256(json.dumps(all_user_parts,sort_keys=True,ensure_ascii=False).encode()).hexdigest())
        return {'requests':len(client.calls),'role_sequence':[r for r,_ in client.calls],
                'text_bytes':text,'image_blocks':images,
                'request_text_bytes':per_request,'max_request_text_bytes':max(per_request,default=0),
                'role_text_bytes':per_role,'decoded_user_payload_sha256':decoded_requests,
                'all_user_content_sha256':all_user_requests,'verified_source_sha256':source_hash,
                'raw_trace_sha256':[hashlib.sha256(json.dumps(t,sort_keys=True,ensure_ascii=False).encode()).hexdigest() for t in traces]}
    cases={}
    for same in (True,False):
        client=Client();agent=MinimalGUIAgent(make_config('full'),client)
        before=b'unchanged-screen';after=before if same else b'changed-screen'
        action=agent.next_action('Enter the requested value in cell B7, then save the spreadsheet.',before)
        agent.observe_result(before,action,after);agent.next_action('Enter the requested value in cell B7, then save the spreadsheet.',after)
        cases['agent_same_frame' if same else 'agent_changed_frame']=stats(client,[agent.trajectory('fixture','sheet','train',True)])
    bad={'action':{'type':'wait'}}
    good={**bad,'route_verdict':'uncertain','route':route(),'local_experiences':[]}
    client=Client([bad,good]);agent=MinimalGUIAgent(make_config('full',design='solver_seed_v1'),client)
    agent.next_action('Enter the requested value in cell B7.',b'frame')
    cases['solver_protocol_repair']=stats(client,[agent.trajectory('fixture','sheet','train',True)])
    traces=[]
    for task in range(4):
        client=Client();agent=MinimalGUIAgent(make_config('full'),client)
        instruction=('In the open spreadsheet, preserve the original worksheets and formulas, '
            'format the exact range B7:F19, use the requested number and date formats, '
            'verify the visible totals and save a copy under the given output filename. '
            'Do not overwrite the original document. Task '+str(task)+'.')
        for step in range(16):
            frame=('frame-'+str(step)).encode();next_frame=('frame-'+str(step+1)).encode()
            action=agent.next_action(instruction,frame)
            agent.observe_result(frame,action,next_frame)
        trace=agent.trajectory('task-'+str(task),instruction,'train',True);trace['official_score']=0
        traces.append(trace)
    for repairs in (False,True):
        cfg=make_config('task_memory' if repairs else 'full',design='solver_seed_v1')
        replies=([{'decision':'propose','task_experiences':[]}]*4+
                 [{'decision':'no_change','reason':'offline fixture abstains'}]) if repairs else None
        client=Client(replies)
        with tempfile.TemporaryDirectory() as td:
            registry=Registry(td,cfg);learner=LearningFunction(cfg,registry,client)
            learner.learn(traces)
            assert all(registry._read()['training_trajectories'][t['task_id']]==t for t in traces)
        cases['learning_four_repairs' if repairs else 'learning_batch']=stats(client,traces)
    # Structure-heavy sample: repeated plans/states contain mostly short strings,
    # so v1's long-string table alone cannot remove the repeated JSON structure.
    rich=copy.deepcopy(traces)
    plan={'hypothesis':'work in visible cells','steps':['select target','enter exact value',
          'inspect visible formula','check requested number format','save workbook'],
          'progress_signal':'visible cell matches request','abandon_when':'wrong workbook is open'}
    state={'app':'spreadsheet','surface':'worksheet','facts':['target cell visible','formula bar open'],
           'unknowns':['save completion not verified']}
    for trace in rich:
        for event in trace['events']:
            event['input']['current_plan']=copy.deepcopy(plan)
            event['input']['current_state']=copy.deepcopy(state)
    client=Client();cfg=make_config('full',design='solver_seed_v1')
    with tempfile.TemporaryDirectory() as td:
        registry=Registry(td,cfg);LearningFunction(cfg,registry,client).learn(rich)
        assert all(registry._read()['training_trajectories'][t['task_id']]==t for t in rich)
    cases['learning_repeated_structures']=stats(client,rich)
    # Short and distinct-input probes establish the fallback behavior.
    for name,payload in [('short_context',{'task':'save','accepted_source_steps':[1]}),
                         ('distinct_context',{'events':[{'note':'unique-'+str(i),'step':i} for i in range(20)]}),
                         ('unique_long_context',{'notes':[('unique context '+str(i)+' ')*30 for i in range(20)]})]:
        from additive.prompting import prepare_messages
        logical=[{'role':'system','content':'Preserve every supplied field and cite only supplied source IDs.'},
                 {'role':'user','content':json.dumps(payload,ensure_ascii=False,separators=(',',':'))}]
        wire,packing=prepare_messages(logical)
        assert wire==logical and packing['changed'] is False,'nonrepeating probe must fall back: '+name
        client=Client();client.calls=[('probe',wire)]
        cases[name]=stats(client)
    # Keep citation identifiers explicit, while long non-ID source descriptions
    # remain eligible for v1 text interning. Guard against over-broad protection.
    source_payload={'sources':[{'task_id':'train','steps':[0,1],
                               'description':'Long exact source description with Unicode 中文. '*80} for _ in range(10)]}
    logical=[{'role':'system','content':'Use only exact visible source IDs and steps.'},
             {'role':'user','content':json.dumps(source_payload,ensure_ascii=False,separators=(',',':'))}]
    wire,_=prepare_messages(logical)
    assert expand_context(json.loads(wire[1]['content']))==source_payload
    client=Client();client.calls=[('probe',wire)]
    cases['source_description_guard']=stats(client)
    return cases


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path,default=Path(__file__).resolve().parents[2]/'ZHv1')
    parser.add_argument('--report',type=Path,default=Path('validation/prompt-efficiency.json'))
    parser.add_argument('--worker',type=Path)
    args=parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker.resolve()),ensure_ascii=True));return
    current=Path(__file__).resolve().parents[1]
    def collect(root):
        run=subprocess.run([sys.executable,'-B',str(Path(__file__).resolve()),'--worker',str(root.resolve())],
                           capture_output=True,text=True,encoding='utf-8',timeout=90)
        if run.returncode:raise RuntimeError(run.stderr[-3000:])
        return json.loads(run.stdout)
    before=collect(args.baseline);after=collect(current);cases={}
    for name,old in before.items():
        new=after[name]
        assert new['requests']==old['requests'] and new['role_sequence']==old['role_sequence']
        assert new['raw_trace_sha256']==old['raw_trace_sha256'],'raw trajectory regression in '+name
        assert new['decoded_user_payload_sha256']==old['decoded_user_payload_sha256'],'decoded evidence regression in '+name
        assert new['all_user_content_sha256']==old['all_user_content_sha256'],'user text/image regression in '+name
        assert new['text_bytes']<=old['text_bytes'],'request grew versus v1 in '+name
        cases[name]={'before':old,'after':new,
                     'text_byte_reduction_percent':round(100*(1-new['text_bytes']/old['text_bytes']),2),
                     'image_blocks_removed':old['image_blocks']-new['image_blocks']}
    report={'measurement':'synthetic offline request text UTF-8 bytes and image block counts',
            'provider_tokens_measured':False,'paid_model_calls':0,'gui_actions':0,
            'baseline':str(args.baseline.resolve()),'optimized':str(current),'cases':cases,
            'baseline_source_sha256':next(iter(before.values()))['verified_source_sha256'],
            'optimized_source_sha256':next(iter(after.values()))['verified_source_sha256'],
            'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'python_version':sys.version,
            'limits':'Not a task-success or actual model-token/cost evaluation. Reference decoding needs model A/B validation.'}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({name:{'text_byte_reduction_percent':row['text_byte_reduction_percent'],
                           'image_blocks_removed':row['image_blocks_removed'],
                           'requests':row['after']['requests']} for name,row in cases.items()},indent=2))


if __name__=='__main__':main()
