import copy
import json
import tempfile
import unittest
from pathlib import Path
from test_common import Fake as FakeClient, screen, cfg as config, action
from adapters.methods import MethodAgent
from adapters.asm_reproduction import AnchorBank, SchemaError


def anchor(content, step, links=(), **kwargs):
    return dict(type='context_info', content=content,
        evidence=[dict(step=step,observation='Visible '+content)],
        links=[dict(target=i,relation='depends_on',reason='Uses observed input') for i in links],**kwargs)


def add(bank, content, step, links=(), **kwargs):
    bank.observe(step,screen(str('white'))['screenshot'])
    return bank.updated(dict(anchors=[anchor(content,step,links,**kwargs)],invalidate=[]),{step},step,set(bank.anchors))


class ASMTests(unittest.TestCase):
    def test_old_anchor_retrieved_with_causal_closure(self):
        bank=add(AnchorBank(),'price A=20',1)
        bank=add(bank,'price B=30',2)
        bank=add(bank,'A cheaper than B',3,['a00001','a00002'])
        for step in range(4,65):
            bank=add(bank,f'Unrelated state {step}',step)
        found=bank.retrieve(['a00003'])
        self.assertEqual([a['id'] for a in found],['a00001','a00002','a00003'])
        self.assertEqual(len(bank.index()),64)
        self.assertEqual(found[0]['evidence'][0]['screenshot'],'screenshot-001.png')
        self.assertEqual(len(found[0]['evidence'][0]['sha256']),64)

    def test_future_unknown_and_unavailable_evidence_rejected_atomically(self):
        bank=add(AnchorBank(),'original',1)
        bank.observe(2,screen()['screenshot'])
        for evidence_step in (0,3,True,1):
            patch=dict(anchors=[anchor('valid',2),anchor('unavailable',evidence_step)],invalidate=[])
            before=copy.deepcopy(bank.anchors)
            with self.assertRaises(SchemaError):
                bank.updated(patch,{2},2,set(bank.anchors))
            self.assertEqual(before,bank.anchors)

    def test_links_require_prior_retrieved_anchor(self):
        bank=add(AnchorBank(),'original',1)
        bank.observe(2,screen()['screenshot'])
        for target,allowed in [('a00002',{'a00001'}),('a00001',set())]:
            with self.assertRaises(SchemaError):
                bank.updated(dict(anchors=[anchor('later',2,[target])],invalidate=[]),{2},2,allowed)

    def test_replacement_retires_stale_dependents_and_preserves_history(self):
        bank=add(AnchorBank(),'price=20',1)
        bank=add(bank,'purchase within limit',2,['a00001'])
        bank=add(bank,'price=200',3,replaces='a00001')
        self.assertEqual([a['content'] for a in bank.index()],['price=200'])
        self.assertEqual(bank.anchors['a00001']['content'],'price=20')
        self.assertFalse(bank.anchors['a00002']['active'])
        self.assertEqual(bank.anchors['a00003']['replaces'],'a00001')
        with self.assertRaises(SchemaError):bank.retrieve(['a00002'])

    def test_explicit_invalidation_needs_evidence(self):
        bank=add(AnchorBank(),'dialog open',1)
        bank.observe(2,screen()['screenshot'])
        invalid=dict(id='a00001',reason='dialog closed',evidence=[])
        with self.assertRaises(SchemaError):
            bank.updated(dict(anchors=[],invalidate=[invalid]),{2},2,{'a00001'})
        invalid['evidence']=[dict(step=2,observation='Main screen visible')]
        updated=bank.updated(dict(anchors=[],invalidate=[invalid]),{2},2,{'a00001'})
        self.assertEqual(updated.index(),[])
        self.assertTrue(bank.anchors['a00001']['active'])

    def test_causal_closure_limit_never_silently_drops_dependencies(self):
        bank=AnchorBank()
        for step in range(1,52):
            bank=add(bank,f'state{step}',step,[] if step==1 else [f'a{step-1:05d}'])
        with self.assertRaisesRegex(SchemaError,'closure'):
            bank.retrieve(['a00051'])

    def test_schema_retry_is_metered_and_does_not_execute_invalid_action(self):
        bad=dict(memory=dict(anchors=[anchor('future',2)],invalidate=[]))
        good=dict(memory=dict(anchors=[anchor('field shown',1)],invalidate=[]))
        client=FakeClient([json.dumps(bad),json.dumps(good),action('pyautogui.click(320,240)')])
        with tempfile.TemporaryDirectory() as tmp:
            agent=MethodAgent(config('asm'),tmp,client)
            _,actions,_=agent.predict('Fill field',screen())
            self.assertIn('click(320, 240',actions[0])
            self.assertEqual(len(client.calls),3)
            self.assertEqual(client.calls[2]['role'],'asm/memory-update/schema-retry')
            self.assertEqual(len(agent.asm.bank.anchors),1)
            self.assertTrue((Path(tmp)/'asm-schema-errors.jsonl').exists())
            self.assertTrue((Path(tmp)/'asm-state-001.json').exists())

    def test_retry_is_bounded_and_budget_stop_propagates(self):
        with tempfile.TemporaryDirectory() as tmp:
            client=FakeClient(['{}','{}',action('pyautogui.sleep(1)')])
            agent=MethodAgent(config('asm'),tmp,client)
            _,actions,info=agent.predict('Goal',screen())
            self.assertEqual(actions,['pyautogui.sleep(1)'])
            self.assertTrue(info['memory_degraded'])
            self.assertEqual(len(client.calls),3)
            self.assertEqual(agent.asm.bank.index(),[])
        class BudgetStop(BaseException):pass
        class StoppedClient(FakeClient):
            def complete(self,*args):raise BudgetStop()
        with tempfile.TemporaryDirectory() as tmp:
            agent=MethodAgent(config('asm'),tmp,StoppedClient([]))
            with self.assertRaises(BudgetStop):agent.predict('Goal',screen())

    def test_memory_is_local_and_task_changes_rejected(self):
        response=json.dumps(dict(memory=dict(anchors=[anchor('local observation',1)],invalidate=[])))
        with tempfile.TemporaryDirectory() as tmp:
            one=MethodAgent(config('asm'),Path(tmp)/'one',FakeClient([response,action('pyautogui.sleep(1)')]))
            two=MethodAgent(config('asm'),Path(tmp)/'two',FakeClient([]))
            one.predict('First goal',screen())
            self.assertEqual(two.asm.bank.index(),[])
            with self.assertRaises(ValueError):
                one.predict('Different goal',screen())

    def test_retrieval_bad_ids_retry_then_select_existing_causal_state(self):
        first=dict(memory=dict(anchors=[anchor('observed price',1)],invalidate=[]))
        bad=dict(subgoal='Compare',anchor_ids=['unknown'],reason='Use price')
        good=dict(subgoal='Compare',anchor_ids=['a00001'],reason='Use price')
        last=dict(memory=dict(anchors=[],invalidate=[]))
        client=FakeClient([json.dumps(first),action('pyautogui.sleep(1)'),json.dumps(bad),json.dumps(good),json.dumps(last),action('pyautogui.sleep(1)')])
        with tempfile.TemporaryDirectory() as tmp:
            agent=MethodAgent(config('asm'),tmp,client)
            agent.predict('Compare prices',screen())
            _,_,info=agent.predict('Compare prices',screen('blue'))
            self.assertEqual(info['retrieved_ids'],['a00001'])
            self.assertEqual(client.calls[4]['role'],'asm/retrieve/schema-retry')
            self.assertEqual(len(client.calls),6)

if __name__=='__main__':unittest.main()
