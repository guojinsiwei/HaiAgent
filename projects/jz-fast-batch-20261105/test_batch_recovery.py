import copy,json,os,sqlite3,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
from batch_recovery import review_closed_reservations,validate_resume_source
ROOT=Path(__file__).resolve().parent

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT);self.root=Path(self.temp.name)
        self.addCleanup(self.temp.cleanup);self.task=self.root/'train-6';self.task.mkdir()
        self.parent={'version_id':'parent'};self.spec={'id':'task-six','instruction':'Test'}
        self.save('controller.json',{'taskId':'task-six','halted':'timeout','events':[{'type':'halt','reason':'timeout'}],
            'collaborationEvolution':self.parent})
        self.save('batch-source.json',json.loads((self.task/'controller.json').read_bytes()))
        self.save('config.json',{'collaboration_source_sha256':'runtime','solver_reasoning_effort':'low','role_reasoning_effort':'low'})
        self.save('task.json',self.spec)
        self.save('result.json',{'task_id':'task-six','phase':'graded','model_requests':1})
        self.save('cost-ledger.jsonl',{'id':1,'role':'monitor','shared_id':'unknown','status':'reserved','charge_cny':2})
        self.save('transport-events.jsonl',{'phase':'request_failed','call_id':1,'detail':{'acceptance':'unknown'}})
        with closing(sqlite3.connect(self.root/'budget.sqlite')) as db, db:
            db.execute('create table calls (id text primary key,bucket text,role text,charge real,status text,created real)')
            db.execute('insert into calls values (?,?,?,?,?,?)',('unknown','batch','monitor',2,'reserved',1))
    def save(self,name,value):(self.task/name).write_text(json.dumps(value)+'\n')
    def test_closed_unknown_stays_reserved_and_fully_charged(self):
        before=(self.root/'budget.sqlite').read_bytes()
        rows=review_closed_reservations(self.root)
        self.assertEqual(rows[0]['retained_cny'],2)
        self.assertEqual((self.root/'budget.sqlite').read_bytes(),before)
    def test_active_or_unproven_request_stops(self):
        self.save('controller.json',{'taskId':'task-six','halted':None,'events':[]})
        with self.assertRaises(RuntimeError):review_closed_reservations(self.root)
    def test_mismatched_charge_stops(self):
        self.save('cost-ledger.jsonl',{'id':1,'role':'monitor','shared_id':'unknown','status':'reserved','charge_cny':1})
        with self.assertRaises(RuntimeError):review_closed_reservations(self.root)
    def test_unknown_external_reservation_stops(self):
        with closing(sqlite3.connect(self.root/'budget.sqlite')) as db, db:
            db.execute('insert into calls values (?,?,?,?,?,?)',('another','batch','solver',2,'reserved',1))
        with self.assertRaises(RuntimeError):review_closed_reservations(self.root)
    def test_resume_preserves_source_and_rejects_drift(self):
        source,proof=validate_resume_source(self.root,'train-6',self.spec,'runtime',self.parent)
        self.assertTrue(source.exists());self.assertEqual(len(proof),5)
        self.save('batch-source.json',{'taskId':'changed'})
        with self.assertRaises(ValueError):validate_resume_source(self.root,'train-6',self.spec,'runtime',self.parent)
    @unittest.skipIf(os.name=='nt','native accounting uses Linux flock')
    def test_native_shared_budget_includes_retained_reservation(self):
        runtime=ROOT/'runtime' if (ROOT/'runtime').exists() else ROOT.parent/'JZ'
        sys.path.insert(0,str(runtime/'yz_source'))
        from python.shared_budget import SharedBudget
        review_closed_reservations(self.root)
        budget=SharedBudget({'path':str(self.root/'budget.sqlite'),'bucket':'batch','total_limit_cny':10,'bucket_limit_cny':10})
        try:
            with self.assertRaises(ValueError):budget.reserve('solver',9)
            identity=budget.reserve('solver',1);budget.settle(identity,0.1)
            with closing(sqlite3.connect(self.root/'budget.sqlite')) as db:
                self.assertEqual(db.execute("select charge,status from calls where id='unknown'").fetchone(),(2.0,'reserved'))
        finally:budget.close()

if __name__=='__main__':unittest.main()
