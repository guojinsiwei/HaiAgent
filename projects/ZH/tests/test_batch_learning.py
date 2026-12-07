import copy,json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'yz_source'))
from python.batch_learning import build_batch_input
from python.collaboration_learning import _bytes,_hash,read_graded_outcome

class BatchLearningTests(unittest.TestCase):
    def inputs(self):
        manifest={'tasks':[{'id':str(i),'split':'train' if i<8 else 'validation','domain':str(i%3)} for i in range(9)],
                  'evolution_plan':{'min_distinct_training_tasks':8,'min_domains':3}}
        sources=[]
        for i in range(8):
            snapshot={'taskId':str(i),'halted':'limit','events':[{'type':'role_applied','role':'planner','step':0},
                {'type':'main_workflow_step','step':0},{'type':'halt','reason':'limit'}],
                'collaborationEvolution':{'version_id':'same','experiences':[],'workflow':{'hook':'agent_main'}}}
            sources.append({'task_id':str(i),'snapshot':snapshot,'snapshot_sha256':_hash(_bytes(snapshot))})
        return manifest,sources
    def test_eight_sources_keep_original_indices_and_three_domains(self):
        manifest,sources=self.inputs();data=build_batch_input(manifest,sources)
        self.assertEqual(len(data['batch_trajectories']),7)
        self.assertEqual(data['batch_policy']['distinct_training_tasks'],8)
        self.assertEqual(data['batch_reference_contracts'][0]['eligible_accepted_event_indices'],[0])
    def test_reject_sparse_duplicate_holdout_tampered_and_mixed_parent(self):
        for mode in ['sparse','duplicate','heldout','hash','parent','domain']:
            with self.subTest(mode=mode):
                manifest,sources=self.inputs()
                if mode=='sparse':sources.pop()
                if mode=='duplicate':sources[-1]=copy.deepcopy(sources[0])
                if mode=='heldout':sources[-1]['task_id']='8'
                if mode=='hash':sources[-1]['snapshot']['events'][0]['role']='monitor'
                if mode=='parent':
                    sources[-1]['snapshot']['collaborationEvolution']['version_id']='other'
                    sources[-1]['snapshot_sha256']=_hash(_bytes(sources[-1]['snapshot']))
                if mode=='domain':
                    for task in manifest['tasks']:task['domain']='os'
                with self.assertRaises(ValueError):build_batch_input(manifest,sources)

    def test_official_score_is_bound_to_training_task_and_supplied_to_learning(self):
        manifest,sources=self.inputs()
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            result = Path(directory) / 'result.json'
            for index in (0,1):
                result.write_text(json.dumps({'task_id':str(index),'official_score':index,
                                              'grader_secret':'must stay out'}),encoding='utf-8')
                sources[index]['graded_outcome'] = read_graded_outcome(directory,str(index))
                with self.assertRaisesRegex(ValueError, 'task ID differs'):
                    read_graded_outcome(directory,'other')
            data = build_batch_input(manifest,sources)
            self.assertEqual(data['graded_outcome']['official_score'],0)
            self.assertEqual(data['batch_trajectories'][0]['graded_outcome']['official_score'],1)
            self.assertNotIn('grader_secret',json.dumps(data))
            result.write_text(json.dumps({'task_id':'1','official_score':0,'error':'network'}),encoding='utf-8')
            self.assertIsNone(read_graded_outcome(directory,'1'))

if __name__=='__main__':unittest.main()
