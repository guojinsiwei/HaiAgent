"""No live calls, Docker, or writes to a campaign directory."""
from pathlib import Path
import tempfile
import threading
from unittest import TestCase
from unittest.mock import patch
import single_recovery as recover


class Recovery(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for obj,name,value in [
            (recover,"B",self.root),(recover,"ROOT",self.root/"separate-parent"),
            (recover,"M",self.root/"maintenance"),(recover,"HOLD",self.root/"HOLD"),
            (recover.api,"B",self.root),(recover.api,"CFG",recover.k.CFG),
            (recover.api,"route_check",lambda:None),(recover.k,"install",lambda plan:None),
            (recover.api.deep,"pricing",lambda cfg:recover.k.RATES)]:
            p=patch.object(obj,name,value)
            p.start()
            self.addCleanup(p.stop)
        recover.M.mkdir()

    def test_first_502_stops_queued_calls(self):
        batch=threading.Barrier(4,timeout=10)
        calls=[]
        def auth(folder,meta,cfg,msg,deadline):
            calls.append(meta)
            batch.wait()
            return None,dict(http=502,error="HTTP 502 Service authentication failed",body_sha="b",
                             charge=.05,uid=folder.name,posted=True,request_id="provider-id")
        def worker(i):
            c=recover.api.Client(self.root/str(i),"rb","synthetic",recover.k.CFG)
            with self.assertRaises(recover.api.Fault):
                c.ask([], .3, 0)
            return c.spent
        with patch.object(recover.api.deep,"call",recover.circuit(auth,recover.stop_once)), \
             patch.object(recover.api.time,"sleep",lambda seconds:None), \
             recover.concurrent.futures.ThreadPoolExecutor(8) as pool:
            costs=list(pool.map(worker,range(8)))
        self.assertEqual(len(calls),4)
        self.assertAlmostEqual(sum(costs),.20)
        recover.stop_once("six engineering failures")
        self.assertEqual(recover.read(recover.HOLD)["reason"],recover.AUTH)
        self.assertEqual(recover.read(recover.HOLD)["request_id"],"provider-id")

    def test_non_auth_502_unchanged(self):
        err=(None,dict(http=502,error="gateway timeout"))
        send=recover.circuit(lambda *args:err,recover.stop_once)
        self.assertEqual(send(None,None,None,None),err)
        self.assertFalse(recover.HOLD.exists())

    def test_preflight_single_failure_then_four_and_no_dispatch(self):
        recover.save(recover.HOLD,recover.FIRST)
        sent=[]
        def fake(folder,meta,cfg,msg,deadline):
            sent.append(meta)
            if len(sent)==1:
                return None,dict(http=502,error="身份认证失败")
            return {"content":"pwd"},dict(http=200,returned=recover.k.MODEL,done=True,tokens=20,reasoning_present=False)
        with patch.object(recover.k.stream,"transport",return_value=fake):
            self.assertFalse(recover.test_endpoint({},recover.FIRST))
            self.assertEqual(len(sent),1)
            self.assertTrue(recover.test_endpoint({},recover.FIRST))
            self.assertEqual(len(sent),6)
            (self.root/"USER-STOP").touch()
            with self.assertRaisesRegex(ValueError,"hold changed"):
                recover.test_endpoint({},recover.FIRST)
            self.assertEqual(len(sent),6)
        self.assertEqual(recover.read(recover.HOLD),recover.FIRST)

    def test_budget_and_unrelated_holds(self):
        recover.save(recover.HOLD,recover.FIRST)
        with patch.object(recover.k,"spent",return_value=.99), \
             patch.object(recover.k.stream,"transport") as transport:
            with self.assertRaisesRegex(ValueError,"budget"):
                recover.test_endpoint({},recover.FIRST)
            transport.return_value.assert_not_called()
        recover.save(recover.HOLD,dict(reason="other"))
        self.assertTrue(recover.blocked(recover.FIRST))

    def test_no_auto_release_on_model_drift(self):
        recover.save(recover.HOLD,recover.FIRST)
        with patch.object(recover.k.stream,"transport",return_value=lambda *args:(
                None,dict(http=200,error="model mismatch"))):
            with self.assertRaisesRegex(ValueError,"model mismatch"):
                recover.test_endpoint({},recover.FIRST)
        self.assertTrue(recover.HOLD.exists())
