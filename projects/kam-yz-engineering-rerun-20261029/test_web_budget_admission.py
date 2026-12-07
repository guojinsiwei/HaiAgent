"""Admission rejects container-invisible or stale authorized budget snapshots."""
from pathlib import Path
import importlib.util,json,sqlite3,tempfile,unittest

spec=importlib.util.spec_from_file_location('budget_admission_dispatch',Path(__file__).with_name('dispatch_v2.py'))
dispatch=importlib.util.module_from_spec(spec);spec.loader.exec_module(dispatch)

class WebBudgetAdmission(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name);self.canonical=self.root/'scheduler';self.release=self.root/'release'
        for root in [self.canonical,self.release]:(root/'control').mkdir(parents=True)
        (self.canonical/'accounting').mkdir()
        config=self.release/'environments/webarena_verified/model-config.json';config.parent.mkdir(parents=True)
        config.write_text(json.dumps(dict(max_input_tokens=1,max_billable_output_tokens=2,input_cny_per_million=1,output_cny_per_million=1)))
        self.bucket='webarena_verified/suz/313';self.job={'benchmark':'webarena_verified','task':'313'}
        for root in [self.canonical,self.release]:(root/'control/task-budget-overrides.json').write_text(json.dumps({self.bucket:16}))
        with sqlite3.connect(self.canonical/'accounting/budget.sqlite') as db:
            db.execute('create table limits(name text,amount real)')
            db.executemany('insert into limits values (?,?)',[('total',800),('bucket:'+self.bucket,16)])
            db.execute('create table calls(bucket text,charge real)')
            db.execute('insert into calls values (?,?)',(self.bucket,7.5))
        previous=dispatch.N;dispatch.N=self.canonical;self.addCleanup(setattr,dispatch,'N',previous)

    def test_matching_regular_snapshot_is_admitted(self):
        room,reservation=dispatch.allowance(self.job,self.release)
        self.assertEqual(room,8.5);self.assertAlmostEqual(reservation,.000003)

    def test_host_resolvable_absolute_symlink_is_rejected(self):
        path=self.release/'control/task-budget-overrides.json';path.unlink()
        path.symlink_to(self.canonical/'control/task-budget-overrides.json')
        self.assertTrue(path.exists())
        with self.assertRaisesRegex(AssertionError,'regular file'):dispatch.allowance(self.job,self.release)

    def test_stale_regular_snapshot_is_rejected(self):
        (self.release/'control/task-budget-overrides.json').write_text(json.dumps({self.bucket:8}))
        with self.assertRaisesRegex(AssertionError,'differs'):dispatch.allowance(self.job,self.release)

    def test_ledger_mismatch_is_still_rejected(self):
        with sqlite3.connect(self.canonical/'accounting/budget.sqlite') as db:
            db.execute('update limits set amount=8 where name=?',('bucket:'+self.bucket,))
        with self.assertRaises(AssertionError):dispatch.allowance(self.job,self.release)

if __name__=='__main__':unittest.main(verbosity=2)
