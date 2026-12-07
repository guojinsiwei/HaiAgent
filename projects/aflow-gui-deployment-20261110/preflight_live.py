"""One real native GUI/official-score check, with no model inference."""
import argparse,hashlib,math,time
from live_runtime import ROOT,FIXED,read,write,episode
import json
CODE=json.dumps({'graph':"class Workflow:\n async def run(self,task,ctx):\n  await ctx.observe()\n  await ctx.act({'type':'hotkey','keys':['esc']})\n  await ctx.finish()\n",'prompt':'INSTRUCTION="zero-model diagnostic"'})

def main(bench):
 rows=read(FIXED/'splits'/bench/'manifest.json')['tasks']
 preferred='13584542-872b-42d8-b299-866967b5c3ef' if bench=='osworld_verified' else '27'
 row=next(x for x in rows if x['id']==preferred and x['split']=='evolution')
 out=ROOT/'preflight'/bench;out.mkdir(parents=True,exist_ok=False)
 write(out/'execution.json',{'at':time.time(),'task':row,'code_sha256':hashlib.sha256(CODE.encode()).hexdigest(),'purpose':'zero-model native production-broker check'})
 result=episode(bench,row,CODE,out,'preflight')
 passed=result['status']=='completed' and result.get('model_requests')==0 and isinstance(result.get('official_score'),(int,float)) and math.isfinite(result['official_score']) and 0<=result['official_score']<=1
 sandbox=read(out/'sandbox-cleanup.json') if (out/'sandbox-cleanup.json').exists() else {}
 passed=passed and sandbox.get('status')=='removed'
 write(out/'preflight.json',{'at':time.time(),'passed':passed,'model_requests':result.get('model_requests'),'diagnostic_GUI_actions':result.get('gui_actions',result.get('executed_batches')),'official_score':result.get('official_score'),'synthetic':False,'scored_as_experiment_result':False,'sandbox_removed':sandbox.get('status')=='removed','error':result.get('error')})
 print(read(out/'preflight.json'))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('benchmark');main(p.parse_args().benchmark)
