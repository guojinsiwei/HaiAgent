"""Test limits across auxiliary roles, retries, concurrent workers and unknown calls."""
import concurrent.futures
from contextlib import closing
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from infra.shared_budget import SharedBudget

class BudgetTests(unittest.TestCase):
    def test_concurrent_all_role_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'ledger.sqlite')
            ledgers=[SharedBudget(dict(path=path,bucket='method/task'+str(i),total_limit_cny=2,bucket_limit_cny=2)) for i in range(10)]
            def reserve(i):
                try:return ledgers[i].reserve(['solver','grounding','critic','memory'][i%4],1)
                except ValueError:return None
            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
                results=list(pool.map(reserve,range(10)))
            self.assertEqual(sum(x is not None for x in results),2)
            with closing(sqlite3.connect(path)) as db:self.assertEqual(db.execute('SELECT SUM(charge) FROM calls').fetchone()[0],2)

    def test_auxiliary_calls_and_clean_retry_share_task_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            config=dict(path=str(Path(tmp)/'ledger.sqlite'),bucket='bench/arm/task',total_limit_cny=5760,bucket_limit_cny=8)
            first=SharedBudget(config)
            first.reserve('solver',4)
            first.reserve('critic',3)
            second=SharedBudget(config)
            with self.assertRaises(ValueError):second.reserve('grounding',2)
            second.reserve('memory',1)
            with self.assertRaises(ValueError):second.reserve('retry',0.01)

    def test_unknown_reservations_survive_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            config=dict(path=str(Path(tmp)/'ledger.sqlite'),bucket='bench/arm/task',total_limit_cny=8,bucket_limit_cny=8)
            SharedBudget(config).reserve('transport_unknown',8)
            with self.assertRaises(ValueError):SharedBudget(config).reserve('solver',0.01)
            with self.assertRaises(ValueError):SharedBudget({**config,'total_limit_cny':16})

if __name__=='__main__':unittest.main()
