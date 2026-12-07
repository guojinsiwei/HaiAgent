"""Native main-entry/request archives and deterministic local fixture freezing.

Capture happens before the graph or any model changes the entry state. Logical
model requests (including schema repairs) are distinct from transport attempts,
whose original native ledger remains the billing source.
"""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import re


def _encoded(value):
    # Native context builders preserve object order inside model-facing JSON
    # text. Keeping that order makes the frozen request byte-equivalent.
    return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf-8')


def _sha(data):return hashlib.sha256(data).hexdigest()


def _write(path,value):path.write_bytes(_encoded(value))


def _history_frames(agent,state):
    observations=agent.observations
    frames={row['id']:row for row in state['frames']}
    known=getattr(agent,'_main_history_frames',None)
    if known is not None and len(known)==len(observations):
        if all(fid in frames and frames[fid]['sha256']==_sha(obs['screenshot'])
               for fid,obs in zip(known,observations)):
            return list(known)
        raise ValueError('main Solver history no longer matches its native frame identities')
    # Imported frozen entries may not have the host tracking attribute. Their
    # screenshots must still match a monotonically ordered original frame list.
    ordered=[row for row in state['frames'] if re.fullmatch(r'F(?:0|[1-9][0-9]*)',row['id'])]
    result=[];cursor=0
    for obs in observations:
        sha=_sha(obs['screenshot'])
        while cursor<len(ordered) and ordered[cursor]['sha256']!=sha:cursor+=1
        if cursor==len(ordered):raise ValueError('native Solver history screenshot unavailable')
        result.append(ordered[cursor]['id']);cursor+=1
    return result


class MainWorkflowTrace:
    @classmethod
    def begin(cls,agent):
        # Minimal host test doubles intentionally have no filesystem. Every
        # real SUZAgent owns a run_dir and therefore always archives the entry.
        if not hasattr(agent,'run_dir'):return None
        return cls(agent)

    def __init__(self,agent):
        state=agent.bridge.call('snapshot');fid=state['current']
        if not re.fullmatch(r'F(?:0|[1-9][0-9]*)',fid):raise ValueError('invalid native trace frame identity')
        self.agent=agent;self.run_dir=Path(agent.run_dir)
        self.directory=self.run_dir/'main-workflow-traces'/fid
        self.directory.mkdir(parents=True,exist_ok=False)
        self.identity={'task_id':state['taskId'],'frame_id':fid}
        self.prefix=[];self.calls=0;self.failures=0
        history_frames=_history_frames(agent,state)
        if len({len(agent.actions),len(agent.cots),len(history_frames)})!=1:
            raise ValueError('native Solver histories have inconsistent lengths')
        agent._main_history_frames=list(history_frames)
        entry={'schema_version':1,'boundary':'before_main_entry',**self.identity,
            'source_identity':copy.deepcopy(self.identity),
            'system_prompt':agent.system_prompt,
            'solver_history':{'actions':copy.deepcopy(agent.actions),'cots':copy.deepcopy(agent.cots),
                              'observation_frames':history_frames},
            'completion_proposal':copy.deepcopy(agent.completion_proposal),
            'observation_sync':copy.deepcopy(agent.observation_sync),
            'failed_role_frames':sorted([list(row) for row in agent.failed_role_frames],key=repr),
            'failed_solver_frames':sorted(agent.failed_solver_frames,key=repr),
            'failure_reviews':copy.deepcopy(agent.failure_reviews)}
        _write(self.directory/'main-entry.json',entry)
        _write(self.directory/'controller.json',state)
        _write(self.directory/'config.json',agent.config)
        (self.directory/'main-prefix.jsonl').touch()

    def _append(self,value):
        with (self.directory/'main-prefix.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(value,ensure_ascii=False)+'\n')
            stream.flush()

    def request(self,role,payload):
        self.calls+=1
        value={'ordinal':self.calls,'role':role,'payload':copy.deepcopy(payload)}
        self._append({'status':'started',**value})
        return value

    def returned(self,request,output):
        if not isinstance(output,str):raise ValueError('main trace model output must be text')
        value={'role':request['role'],'payload':request['payload'],'output':output}
        self.prefix.append(value)
        self._append({'status':'returned','ordinal':request['ordinal'],'output':output})

    def failed(self,request,error):
        self.failures+=1
        self._append({'status':'failed','ordinal':request['ordinal'],
            'error_type':type(error).__name__,'acceptance':getattr(error,'acceptance',None)})

    def seal(self,completed=False,error=None):
        try:
            state=self.agent.bridge.call('snapshot')
            execution=state.get('mainWorkflowExecution') or {}
            boundary=execution.get('status');halted=state.get('halted')
            pending=bool(state.get('pendingAction'))
        except BaseException as unavailable:
            boundary='controller_unavailable';halted=None;pending=None
            error=error or unavailable
        ledgers={}
        for name in ('cost-ledger.jsonl','model-responses.jsonl','requests.jsonl'):
            path=self.run_dir/name
            if path.is_file():
                data=path.read_bytes();ledgers[name]={'sha256':_sha(data),'bytes':len(data)}
        _write(self.directory/'main-prefix.json',self.prefix)
        _write(self.directory/'trace-status.json',{'schema_version':1,**self.identity,
            'producer':'native_main_workflow_trace','completed':bool(completed),
            'boundary':boundary,'pending_action':pending,'halted':halted,
            'logical_requests':self.calls,'returned_requests':len(self.prefix),'failed_requests':self.failures,
            'error_type':type(error).__name__ if error is not None else None,
            'synthetic':bool(getattr(self.agent.client,'testing',False)),'source_ledgers':ledgers})


def freeze_main_trace(run_dir,frame_id,destination):
    """Copy one sealed production prefix and its immutable inputs to a fixture.

    This function takes source paths only; callers cannot replace model inputs,
    histories, controller state or responses. No model or GUI is invoked.
    """
    run=Path(run_dir).resolve();destination=Path(destination).resolve()
    if not isinstance(frame_id,str) or not re.fullmatch(r'F(?:0|[1-9][0-9]*)',frame_id):
        raise ValueError('invalid trace frame identity')
    source=(run/'main-workflow-traces'/frame_id).resolve()
    if not source.is_relative_to(run):raise ValueError('trace path outside source run')
    if destination.exists():raise ValueError('fixture destination must be fresh')
    names=('controller.json','main-entry.json','config.json','main-prefix.json','main-prefix.jsonl','trace-status.json')
    contents={name:(source/name).read_bytes() for name in names}
    status=json.loads(contents['trace-status.json']);state=json.loads(contents['controller.json'])
    entry=json.loads(contents['main-entry.json']);prefix=json.loads(contents['main-prefix.json'])
    identity={'task_id':state['taskId'],'frame_id':state['current']}
    if (identity['frame_id']!=frame_id or entry.get('source_identity')!=identity or
        any(entry.get(k)!=v or status.get(k)!=v for k,v in identity.items()) or
        status.get('producer')!='native_main_workflow_trace' or status.get('completed') is not True or
        status.get('boundary') not in ('waiting_observation','terminal') or status.get('failed_requests')!=0 or
        state.get('pendingAction') or state.get('halted')):
        raise ValueError('main trace is not a complete native observation prefix')
    events=[json.loads(line) for line in contents['main-prefix.jsonl'].splitlines() if line.strip()]
    reconstructed=[];pending=None
    for event in events:
        if event.get('status')=='started' and pending is None and event.get('ordinal')==len(reconstructed)+1:
            pending=event
        elif (event.get('status')=='returned' and pending is not None and
              event.get('ordinal')==pending['ordinal'] and isinstance(event.get('output'),str)):
            reconstructed.append({'role':pending['role'],'payload':pending['payload'],'output':event['output']});pending=None
        else:raise ValueError('main trace contains interrupted or reordered logical requests')
    if (pending is not None or not 1<=len(prefix)<=64 or prefix!=reconstructed or
        status.get('logical_requests')!=len(prefix) or status.get('returned_requests')!=len(prefix)):
        raise ValueError('main trace prefix does not match its original call archive')
    source_hashes={name:_sha(contents[name]) for name in names};ledger_hashes={}
    for name,descriptor in status.get('source_ledgers',{}).items():
        if name not in ('cost-ledger.jsonl','model-responses.jsonl','requests.jsonl'):
            raise ValueError('unknown source ledger')
        length=descriptor.get('bytes')
        if not isinstance(length,int) or length<0:raise ValueError('invalid source ledger bound')
        with (run/name).open('rb') as stream:data=stream.read(length)
        if len(data)!=length or _sha(data)!=descriptor.get('sha256'):raise ValueError('source ledger prefix changed')
        key='ledgers/'+name;contents[key]=data;ledger_hashes[key]=_sha(data)
    for frame in state['frames']+state.get('transientFrames',[]):
        fid=frame['id']
        if not re.fullmatch(r'(?:F(?:0|[1-9][0-9]*)|T(?:0|[1-9][0-9]*)_[0-9]+)',fid):raise ValueError('invalid source screenshot identity')
        data=(run/'frames'/(fid+'.png')).read_bytes()
        if _sha(data)!=frame['sha256']:raise ValueError('source screenshot changed')
        if 'frames/'+fid+'.png' in contents and contents['frames/'+fid+'.png']!=data:
            raise ValueError('conflicting source screenshot identity')
        contents['frames/'+fid+'.png']=data
    contents['original-request.json']=_encoded(prefix[0]['payload'])
    contents['freeze_source.json']=_encoded({'schema_version':1,'producer':'native_main_workflow_trace',
        **identity,'source_trace_dir':str(source),'files':source_hashes,'ledger_files':ledger_hashes,
        'synthetic':status.get('synthetic') is True})
    destination.mkdir(parents=True)
    for name,data in contents.items():
        path=destination/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    manifest={'schema_version':1,'files':{name:_sha(data) for name,data in contents.items()}}
    _write(destination/'freeze.json',manifest)
    return manifest
