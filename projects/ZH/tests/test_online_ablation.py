import copy,json,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]
TEMP=ROOT/'.test-tmp';TEMP.mkdir(exist_ok=True)
sys.path[:0]=[str(ROOT/'yz_source'),str(ROOT/'ablation/online')]
from python.online_ablation import validate_active_mask,validate_proposal_mask,learning_contract
from python.evaluation_runner import validate_miniwob_environment
import plan as online_plan
import run as online_run
from summarize import summarize


class OnlineTests(unittest.TestCase):
    def test_stream_is_paired_and_development_never_enters_training(self):
        m=online_plan.build_manifest();online_plan.validate_manifest(m)
        self.assertEqual(len(m['tasks']),100);self.assertEqual(len(m['arms']),4)
        self.assertEqual([c['after_episode'] for c in m['checkpoints']],list(range(10,100,10)))
        self.assertEqual({t['domain'] for t in m['tasks'][:10]},{'form','search','navigation'})
        m['tasks'][0]['id']=m['checkpoints'][0]['local_sources'][0]['id']
        with self.assertRaises(ValueError):online_plan.validate_manifest(m)

    def test_ten_long_trajectories_fit_the_shared_learning_input_bound(self):
        from test_batch_input_evidence import BatchInputEvidenceTests
        from python.batch_learning import build_batch_input
        from python.collaboration_learning import _bytes,_hash
        fixture=BatchInputEvidenceTests();sources=[];tasks=[]
        for i in range(10):
            snapshot=fixture.snapshot('long-'+str(i))
            snapshot['feedback'][-1]['latest_action']['reason']='Observed evidence. '*2000
            sources.append({'task_id':snapshot['taskId'],'snapshot':snapshot,'snapshot_sha256':_hash(_bytes(snapshot))})
            tasks.append({'id':snapshot['taskId'],'split':'train','domain':['form','search','navigation'][i%3]})
        data=build_batch_input({'tasks':tasks,'evolution_plan':{'min_distinct_training_tasks':10,'min_domains':3}},sources)
        self.assertLessEqual(len(_bytes(data).decode('utf-8')),240000)
        self.assertEqual(len(data['batch_trajectories']),9)

    def test_masks_reject_forbidden_proposals_without_filtering_raw_output(self):
        for arm,kind in [('without_task','task'),('without_collaboration','collaboration')]:
            proposal={'experiences':[{'kind':kind}]};before=copy.deepcopy(proposal)
            with self.assertRaises(ValueError):validate_proposal_mask(arm,proposal)
            self.assertEqual(proposal,before)
        for key in ('workflow','execution_policy'):
            with self.assertRaises(ValueError):validate_proposal_mask('without_collaboration',{'experiences':[],key:{}})
        with self.assertRaises(ValueError):validate_proposal_mask('full',{'experiences':[{}]})
        with self.assertRaises(ValueError):learning_contract('typo')
        validate_proposal_mask('without_task',{'experiences':[{'kind':'collaboration'}],'workflow':{}})
        validate_proposal_mask('without_collaboration',{'experiences':[{'kind':'task'}]})

    def test_no_collaboration_arm_cannot_inherit_changed_graph(self):
        initial={'workflow':{'id':'initial'},'experiences':[]}
        validate_active_mask('without_collaboration',initial,initial)
        with self.assertRaises(ValueError):validate_active_mask('without_collaboration',{'workflow':{},'experiences':[]},initial)

    def test_collaboration_only_candidate_retains_history_without_paid_runtime_evaluation(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as temp:
            root=Path(temp);armroot=root/'arms/full';armroot.mkdir(parents=True)
            parent={'id':'parent','experiences':[],'workflow':{'id':'same-graph'}}
            candidate={**copy.deepcopy(parent),'id':'candidate','parent':'parent',
                'experiences':[{'kind':'collaboration','lesson':'Inspect recurring handoff omissions'}]}
            current={'registry_version_id':'parent','config':copy.deepcopy(parent)}
            online_run.save(armroot/'initial.json',{'config':parent})
            coverage={'hypotheses_total':1,'hypotheses_supplied':1,'hypotheses_omitted':0,
                'historical_sources_supplied':2}
            learned={'status':'lanes_completed','lanes':{'task':{'status':'disabled'},
                'workflow':{'status':'candidate_recorded','candidate':candidate,'history_coverage':coverage}}}
            def cli(plan,operation,*args):
                if operation=='status':return {'versions':{'parent':parent,'candidate':candidate}}
                self.assertEqual(operation,'runtime-config');return current
            runtime=types.SimpleNamespace(MeteredClient=Mock(return_value=types.SimpleNamespace(shared=None)))
            with patch.object(online_run,'base_config',return_value={}),\
                 patch.dict(sys.modules,{'python.runtime':runtime}),\
                 patch('python.batch_learning.learn_batch_lanes',return_value=learned) as learn,\
                 patch.object(online_run,'cli',side_effect=cli),\
                 patch.object(online_run,'prepare_suite') as prepare:
                update=online_run.evolve(root,{'node':'node'},{},'full',{'after_episode':10},current,[])
            learn.assert_called_once();prepare.assert_not_called()
            self.assertEqual(update['evaluations']['workflow']['evaluation']['status'],'hypotheses_only_no_runtime_change')
            self.assertEqual(update['learning']['lanes']['workflow']['candidate'],candidate)
            self.assertEqual(update['learning']['lanes']['workflow']['history_coverage'],coverage)
            self.assertFalse(update['published']);self.assertFalse(update['workflow_changed'])
            self.assertEqual(online_run.read(armroot/'updates/10/summary.json'),update)

    def test_old_coverage_candidate_gets_one_later_opportunity_without_new_proposal(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as temp:
            root=Path(temp);armroot=root/'arms/full';armroot.mkdir(parents=True)
            parent={'id':'parent','experiences':[],'workflow':{'id':'old-graph'}}
            candidate={**copy.deepcopy(parent),'id':'pending','parent':'parent','workflow':{'id':'changed-graph'}}
            current={'registry_version_id':'parent','config':copy.deepcopy(parent)}
            online_run.save(armroot/'initial.json',{'config':parent})
            online_run.save(armroot/'updates/10/summary.json',{'learning':{'status':'candidate_recorded',
                'candidate':candidate},'evaluation':{'candidate_id':'pending','status':'blocked_coverage'}})
            learned={'status':'lanes_completed','lanes':{'task':{'status':'disabled'},
                'workflow':{'status':'no_candidate','reason':'No additional supported change'}}}
            def cli(plan,operation,*args):
                if operation=='status':return {'active':'parent','versions':{'parent':parent,'pending':candidate}}
                self.assertEqual(operation,'runtime-config');return current
            runtime=types.SimpleNamespace(MeteredClient=Mock(return_value=types.SimpleNamespace(shared=None)))
            with patch.object(online_run,'base_config',return_value={}),\
                 patch.dict(sys.modules,{'python.runtime':runtime}),\
                 patch('python.batch_learning.learn_batch_lanes',return_value=learned),\
                 patch.object(online_run,'cli',side_effect=cli),\
                 patch.object(online_run,'prepare_suite',return_value=None) as prepare:
                update=online_run.evolve(root,{'node':'node'},{},'full',{'after_episode':20},current,[])
            prepare.assert_called_once()
            self.assertEqual(prepare.call_args.args[5]['id'],'pending')
            evaluation=update['evaluations']['workflow']
            self.assertEqual(evaluation['evaluation_selection']['origin'],'pending')
            self.assertEqual(evaluation['evaluation']['candidate_id'],'pending')
            self.assertTrue(evaluation['evaluation']['retry_on_future_coverage'])
            self.assertFalse(update['published'])

    def test_forbidden_model_output_never_reaches_native_candidate_store(self):
        from test_batch_input_evidence import BatchInputEvidenceTests
        from python.batch_learning import learn_batch
        from python.collaboration_learning import _bytes
        manifest,sources=BatchInputEvidenceTests().batch()
        with tempfile.TemporaryDirectory(dir=TEMP) as temp:
            root=Path(temp);files=[];operations=[]
            for i,row in enumerate(sources):
                file=root/f'{i}.json';file.write_bytes(_bytes(row['snapshot']));files.append(file)
            class Client:
                testing=True
                def complete(self,role,payload):
                    self.contract=payload['messages'][0]['content']
                    return json.dumps({'experiences':[{'kind':'task'}],'retire_ids':[],'reason':'forbidden test lesson',
                        'workflow_decision':{'action':'no_change','reason':'Graph already handles the observation'}})
            client=Client()
            def command(node,op,*args):
                operations.append(op)
                if op=='runtime-config':return {'config':sources[0]['snapshot']['collaborationEvolution']}
                if op=='ingest':return {}
                self.fail('forbidden output reached '+op)
            cfg={'online_ablation_arm':'without_task','batch_registry':str(root/'registry'),
                 'role_model':'synthetic','max_output_tokens':1000}
            with patch('python.batch_learning._command',side_effect=command):
                with self.assertRaisesRegex(ValueError,'ablation prohibits'):
                    learn_batch(cfg,manifest,files,root/'learning',client)
            self.assertNotIn('propose',operations)
            self.assertIn('Only kind=collaboration',client.contract)
            self.assertEqual(json.loads((root/'learning/response-0.txt').read_bytes())['experiences'],[{'kind':'task'}])

    def test_budget_reads_old_settlement_and_reservation_without_writing(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as temp:
            path=Path(temp)/'ledger.sqlite'
            with closing(sqlite3.connect(path)) as db,db:
                db.execute('CREATE TABLE limits(name TEXT,amount REAL)')
                db.executemany('INSERT INTO limits VALUES (?,?)',[('total',100),('bucket:ablation',100)])
                db.execute('CREATE TABLE calls(status TEXT,charge REAL)')
                db.executemany('INSERT INTO calls VALUES (?,?)',[('settled',1.18),('reserved',4.67)])
            before=path.read_bytes();rows=online_plan.remaining(path)
            self.assertEqual(sum(r[2] for r in rows),5.85);self.assertEqual(path.read_bytes(),before)
            with closing(sqlite3.connect(path)) as db,db:db.execute('UPDATE limits SET amount=200')
            with self.assertRaises(ValueError):online_plan.remaining(path)

    def test_stop_marker_prevents_any_live_start(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as temp:
            root=Path(temp);(root/'USER-STOP.json').write_text('{}')
            with patch.object(online_run,'load_plan',return_value=({},{})),patch.object(online_run.subprocess,'run') as child:
                with self.assertRaisesRegex(RuntimeError,'Run stopped'):online_run.execute(root)
                child.assert_not_called()

    def test_scores_are_sealed_before_learning_and_new_version_only_reaches_later_tasks(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as temp:
            root=Path(temp);arm='full';(root/'arms'/arm).mkdir(parents=True)
            manifest=online_plan.build_manifest();version=[0];seen=[];updates=[]
            def current(*args):return {'registry_version_id':str(version[0]),'config':{'version_id':str(version[0])}}
            def episode(root,plan,arm,job,cfg,out):
                seen.append(cfg['registry_version_id']);out.mkdir(parents=True)
                (out/'batch-source.json').write_text('{}')
                return {'official_score':1}
            def evolve(root,plan,manifest,arm,checkpoint,cfg,sources):
                index=checkpoint['after_episode'];state=online_run.read(root/'arms'/arm/'status.json')
                self.assertEqual(len(state['results']),index)
                self.assertEqual([int(p.parent.name) for p in sources],list(range(index-9,index+1)))
                self.assertNotIn('official_score',json.loads(sources[0].read_bytes()))
                updates.append(index);version[0]+=1
                return {'published':True,'workflow_changed':True}
            with patch.object(online_run,'load_plan',return_value=({'assets':temp,'osworld':temp},manifest)),\
                 patch.object(online_run,'cli',side_effect=current),patch.object(online_run,'episode',side_effect=episode),\
                 patch.object(online_run,'evolve',side_effect=evolve):
                online_run.run_arm(root,arm)
            self.assertEqual(seen,[str(i//10) for i in range(100)])
            self.assertEqual(updates,list(range(10,100,10)))
            report=summarize(root)
            self.assertEqual(report['paired_tasks'],0)
            self.assertIsNone(report['arms']['without_task']['success_rate'])
            self.assertEqual(report['arms']['full']['graph_updates'],9)

    def test_miniwob_evaluator_rejects_uncontrolled_environment_options(self):
        validate_miniwob_environment({'task_name':'search-engine','seed':12})
        for env in ({'task_name':'../evil','seed':12},{'task_name':'search-engine','seed':True},
                    {'task_name':'search-engine','seed':12,'action_mapping':'anything'}):
            with self.assertRaises(ValueError):validate_miniwob_environment(env)


if __name__=='__main__':unittest.main()
