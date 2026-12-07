from pathlib import Path
import json,sys
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'runtime-r4/yz_source'))
from python import main_workflow_evaluation as m
from python import main_workflow_execution as host
reqfile=list((R/'workflow-evaluation-r4/worker/jobs').glob('*/coverage/*baseline*/preflight-request.json'))[0]
request=json.loads(reqfile.read_bytes());out=R/'preflight-role-diagnostic';out.mkdir();request['output_dir']=str(out)
prep=m.prepare_main_input
prepared=None
def prepare(*args):
    global prepared
    prepared=prep(*args);return prepared
m.prepare_main_input=prepare
execute=host.execute_main_workflow
def wrapped(agent,*args,**kwargs):
    client=agent.client;complete=client.complete
    def call(role,payload):
        index=client.index
        row=prepared['prefix'][index] if index<len(prepared['prefix']) else None
        print(json.dumps({'index':index,'expected_role':row['role'] if row else None,'actual_role':role,'schedule':agent.bridge.call('schedule')}),flush=True)
        return complete(role,payload)
    client.complete=call
    try:return execute(agent,*args,**kwargs)
    finally:
        state=agent.bridge.call('snapshot')
        print(json.dumps({'last_events':state['events'][-12:],'source':{'contract':prepared['state']['contractReady'],'lastPlan':prepared['state']['lastPlan'],'lastMonitor':prepared['state']['lastMonitor']}}),flush=True)
host.execute_main_workflow=wrapped
try:m.main_preflight(request,out)
except BaseException as error:print(type(error).__name__,str(error))
