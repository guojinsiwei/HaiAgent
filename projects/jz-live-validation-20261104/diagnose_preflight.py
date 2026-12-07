from pathlib import Path
import json,sys,copy,difflib
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R/'runtime-r4/yz_source'))
from python import main_workflow_evaluation as m
requests=list((R/'workflow-evaluation-r4/worker/jobs').glob('*/coverage/*baseline*/preflight-request.json'))
request=json.loads(requests[0].read_bytes());out=R/'preflight-diagnostic';out.mkdir();request['output_dir']=str(out)
saved=[];original=m.comparable_request
def capture(value):
    normalized=original(value);saved.append(copy.deepcopy(normalized));return normalized
m.comparable_request=capture
try:m.main_preflight(request,out)
except BaseException as error:print(type(error).__name__,str(error))
def diff(a,b,path=''):
    if type(a)!=type(b):return [{'path':path,'types':[type(a).__name__,type(b).__name__]}]
    if isinstance(a,dict):
        rows=[]
        for k in set(a)|set(b):rows+=diff(a.get(k),b.get(k),path+'.'+k)
        return rows
    if isinstance(a,list):
        if len(a)!=len(b):return [{'path':path,'lengths':[len(a),len(b)]}]
        return sum([diff(x,y,path+f'.{i}') for i,(x,y) in enumerate(zip(a,b))],[])
    if a==b:return []
    if isinstance(a,str):
        if a.startswith('data:') or b.startswith('data:'):return [{'path':path,'image_mismatch':True}]
        try:return diff(json.loads(a),json.loads(b),path+'.json')
        except (ValueError,TypeError):
            changes=list(difflib.unified_diff(a.splitlines(),b.splitlines(),n=1))
            return [{'path':path,'difference':changes[:20]}]
    return [{'path':path,'before':a,'after':b}]
for i in range(0,len(saved)-1,2):
    if saved[i]!=saved[i+1]:
        (out/'expected.json').write_text(json.dumps(saved[i]));(out/'actual.json').write_text(json.dumps(saved[i+1]))
        print(json.dumps(diff(saved[i],saved[i+1]),ensure_ascii=False));break
