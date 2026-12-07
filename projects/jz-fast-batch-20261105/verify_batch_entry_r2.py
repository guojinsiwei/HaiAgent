"""Synthetic end-to-end test through the real Python learner and Node registry."""
from pathlib import Path
import json,sys,tempfile,subprocess,os
P=Path(__file__).resolve().parent;JZ=P/'runtime-r2' if (P/'runtime-r2').is_dir() else P.parent/'JZ'
sys.path.insert(0,str(JZ/'yz_source'))
from python.batch_learning import learn_batch
from python.collaboration_learning import _bytes

def main():
    with tempfile.TemporaryDirectory(dir=P) as temporary:
        folder=Path(temporary);registry=folder/'registry'
        def cli(*args):return json.loads(subprocess.check_output([os.environ.get('NODE','node'),str(JZ/'cli.mjs'),*args],text=True,encoding='utf-8'))
        cli('init','--registry',str(registry),'--main-workflow','yes')
        parent=cli('runtime-config','--registry',str(registry),'--mode','enforce')['config']
        manifest=json.loads((P/'manifest.json').read_bytes());sources=[]
        for task in [row for row in manifest['tasks'] if row['split']=='train']:
            snap={'taskId':task['id'],'instruction':task['instruction'],'step':1,'halted':'limit',
                'collaborationEvolution':parent,'events':[{'type':'role_applied','role':'planner','step':0},
                    {'type':'main_workflow_step','step':0},{'type':'halt','reason':'limit','step':1}],'evidence':{}}
            path=folder/(task['id']+'.json');path.write_bytes(_bytes(snap));sources.append(path)
        class Fake:
            testing=True
            calls=0
            def complete(self,role,payload):
                self.calls+=1;assert payload['reasoning_effort']=='low'
                data=json.loads(payload['messages'][1]['content']);rows=[data,*data['batch_trajectories']]
                citations=[{'task_id':r['task']['taskId'],'snapshot_sha256':r['source_sha256'],
                    'evidence_ids':[],'event_indices':[0,1],'outcome':'unknown'} for r in rows]
                common={'condition':'The route prerequisite is uncertain','avoid_when':'Current evidence verifies the prerequisite',
                    'lesson':'Check the prerequisite before repeating a route','roles':{'planner':'Identify the prerequisite',
                    'solver':'Inspect the prerequisite','monitor':'Report contradictory observations'},'signals':['prerequisite']}
                return json.dumps({'experiences':[{**common,'kind':'task','sources':[citations[0]]},
                    {**common,'kind':'collaboration','sources':citations[1:3]}],
                    'retire_ids':[],'reason':'Synthetic batch integration fixture',
                    'workflow':parent['workflow'],'workflow_sources':citations[:2]})
        client=Fake();config={'role_model':'synthetic','max_output_tokens':32768,'batch_registry':str(registry)}
        result=learn_batch(config,manifest,sources,folder/'learning',client,os.environ.get('NODE','node'))
        assert result['status']=='candidate_recorded' and client.calls==1
        assert result['candidate']['quarantined'] is True
        assert len(result['candidate']['training_tasks'])==8
        assert {r['kind'] for r in result['candidate']['experiences']}=={'task','collaboration'}
        assert cli('status','--registry',str(registry))['active']!=result['candidate']['id']
        try:learn_batch(config,manifest,sources,folder/'learning',client)
        except FileExistsError:pass
        else:raise AssertionError('Duplicate paid attempt was not blocked')
        assert client.calls==1
    print('PASS: 8 frozen sources -> low-effort learner -> typed candidate -> quarantine, no activation, duplicate attempt blocked; paid calls 0')

if __name__=='__main__':main()
