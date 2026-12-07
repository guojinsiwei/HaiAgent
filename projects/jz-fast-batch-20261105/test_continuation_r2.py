import copy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from continue_evaluation_r2 import (budget_snapshot, check_budget, preflight, validate_candidate,
    validate_saved_episode, validate_config, reject_prior_paid_worker)


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        temp_root=Path(__file__).parent/'.test-tmp'
        temp_root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temp_root)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.write('authorization.json', {'status':'approved','budget_cny':10,'reasoning_effort':'low'})
        self.write('launch-r2.json', {'pid':123})
        self.parent = {'version_id':'baseline','experiences':[], 'workflow':{'hook':'agent_main'}}
        self.overrides = {'solver_reasoning_effort':'low','role_reasoning_effort':'low','output_recovery_reasoning_effort':'low',
                          'max_steps':10,'max_seconds':600}
        self.write('low-effort-profile.json', {'runtime_overrides': self.overrides})
        self.config = dict(self.overrides, collaboration_source_sha256='lock', collaboration_evolution=self.parent,
            allow_live=True, monetary_limits_disabled=False, transport_recoveries=0, budget_cny=2,
            shared_budget={'path':str(self.root/'budget.sqlite'),'bucket':'batch','total_limit_cny':10,'bucket_limit_cny':10})
        with closing(sqlite3.connect(self.root/'budget.sqlite')) as db, db:
            db.execute('create table calls(id text,bucket text,role text,charge real,status text,created real)')
            db.execute('create table limits(name text,amount real)')
            db.executemany('insert into limits values (?,?)',[('total',10),('bucket:batch',10)])
            db.executemany('insert into calls values (?,?,?,?,?,?)',[
                ('a','batch','solver',1.2,'reserved',1),('b','batch','monitor',1.1,'reserved',2),
                ('c','batch','solver',2.0,'settled',3)])
        pending=budget_snapshot(self.root)['pending']
        self.write('retained-reservations.json', {'database_mutated':False,
            'records':[{'classification':'closed_request_cost_unknown','reservation':row} for row in pending]})

    def write(self,name,value):
        path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value),encoding='utf-8')

    def test_preflight_is_read_only_and_keeps_reserved_cost(self):
        raw=(self.root/'budget.sqlite').read_bytes()
        launch,account=preflight(self.root,process_alive=lambda pid:False)
        self.assertEqual(launch['pid'],123)
        self.assertAlmostEqual(account['charged_and_reserved_cny'],4.3)
        self.assertAlmostEqual(account['remaining_cny'],5.7)
        self.assertEqual((self.root/'budget.sqlite').read_bytes(),raw)

    def test_live_process_and_user_stop_block_before_any_resume(self):
        with self.assertRaisesRegex(ValueError,'still alive'):
            preflight(self.root,process_alive=lambda pid:True)
        self.write('USER-STOP.json',{})
        with self.assertRaisesRegex(ValueError,'user stop'):
            preflight(self.root,process_alive=lambda pid:False)

    def test_new_unknown_or_released_old_reservation_blocks(self):
        with closing(sqlite3.connect(self.root/'budget.sqlite')) as db, db:
            db.execute("insert into calls values ('d','batch','solver',.5,'reserved',4)")
        with self.assertRaisesRegex(ValueError,'new or changed unknown'):check_budget(self.root)
        with closing(sqlite3.connect(self.root/'budget.sqlite')) as db, db:
            db.execute("delete from calls where id='d'")
            db.execute("update calls set status='settled',charge=.01 where id='a'")
        with self.assertRaisesRegex(ValueError,'new or changed unknown'):check_budget(self.root)

    def test_prior_paid_worker_cannot_be_replayed(self):
        self.write('evaluation-r2/background-state.json', {'jobs':{'x':{'attempts':[]}}})
        reject_prior_paid_worker(self.root)
        self.write('evaluation-r2/background-state.json', {'jobs':{'x':{'attempts':[{'status':'settled'}]}}})
        with self.assertRaisesRegex(ValueError,'prior paid evaluation'):reject_prior_paid_worker(self.root)

    def test_only_recorded_unpublished_current_parent_candidate_continues(self):
        previous={'finished':123,'status':'blocked_local_coverage'}
        learning={'status':'candidate_recorded','candidate':{'id':'new'}}
        registry={'active':'old','versions':{'new':{'id':'new','parent':'old'}},'history':[]}
        self.assertEqual(validate_candidate(previous,learning,registry)['id'],'new')
        for mode in ('running','published','stale','quarantined','no_candidate','history'):
            with self.subTest(mode=mode):
                p,l,r=copy.deepcopy(previous),copy.deepcopy(learning),copy.deepcopy(registry)
                if mode=='running':p['status']='validation-source-r2-4'
                if mode=='published':r['active']='new'
                if mode=='stale':r['active']='else'
                if mode=='quarantined':r['versions']['new']['quarantined']=True
                if mode=='no_candidate':l['status']='failed'
                if mode=='history':r['history']=[{'action':'promote','to':'new'}]
                with self.assertRaises(ValueError):validate_candidate(p,l,r)

    def test_budget_and_low_effort_config_are_immutable(self):
        validate_config(self.config,self.root,'lock',self.parent)
        for key,value in [('role_reasoning_effort','high'),('transport_recoveries',1),('budget_cny',3),
                          ('monetary_limits_disabled',True),('max_steps',50)]:
            config=copy.deepcopy(self.config);config[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                validate_config(config,self.root,'lock',self.parent)
        config=copy.deepcopy(self.config);config['shared_budget']['path']=str(self.root/'new-budget.sqlite')
        with self.assertRaises(ValueError):validate_config(config,self.root,'lock',self.parent)

    def test_completed_validation_is_reused_but_partial_or_wrong_parent_stops(self):
        folder='validation-source-r2-1'
        task={'id':'heldout','instruction':'test'};row={'id':'heldout'}
        self.write(folder+'/task.json',task)
        self.write(folder+'/config.json',self.config)
        self.write(folder+'/controller.json',{'taskId':'heldout','halted':'limit',
            'events':[{'type':'halt','reason':'limit'}],'collaborationEvolution':self.parent})
        with self.assertRaisesRegex(ValueError,'incomplete prior'):
            validate_saved_episode(self.root/folder,row,task,'lock',self.parent,self.root)
        self.write(folder+'/result.json',{'task_id':'heldout','phase':'graded'})
        proof=validate_saved_episode(self.root/folder,row,task,'lock',self.parent,self.root)
        self.assertEqual(len(proof['proofs']),4)
        bad=copy.deepcopy(self.config);bad['collaboration_evolution']={'version_id':'candidate'}
        self.write(folder+'/config.json',bad)
        with self.assertRaisesRegex(ValueError,'parent changed'):
            validate_saved_episode(self.root/folder,row,task,'lock',self.parent,self.root)

    def test_shared_budget_limit_change_is_rejected(self):
        with closing(sqlite3.connect(self.root/'budget.sqlite')) as db, db:
            db.execute("update limits set amount=20 where name='total'")
        with self.assertRaisesRegex(ValueError,'10 CNY limits changed'):
            budget_snapshot(self.root)


if __name__=='__main__':unittest.main()
