import asyncio,fcntl,importlib.util,json,multiprocessing as mp,tempfile,time,unittest
from pathlib import Path
import priority_admission as admission
from zh_dispatch_policy import VERSION,choose,fair_choose,metadata,select_ticket,granted
def t(name,group,at,stage='solve',version=VERSION):return dict(name=name,group=group,at=at,stage=stage,policy_version=version)
def runner(root,group,which,q):
 root=Path(root);case=root/('maintenance/zh-v3/arms/full/train/task-1' if group=='ZH' else 'arms/'+group+'/train/task-1');case.mkdir(parents=True)
 (case/'execution.json').write_text(json.dumps({'config':{'arm':'full' if group=='ZH' else group},'task':{'split':'train'},'purpose':'episode'}))
 admission.effective_counts=lambda root:{'ZH':999,'baseline':0,'full':50}
 if which=='execution':guard=admission.priority_slot(root,case,lambda:False)
 else:
  from cold_admission import cold_start_slot
  guard=cold_start_slot(root,case,lambda:False)
 with guard:q.put(group);time.sleep(.08)
class PolicyTests(unittest.TestCase):
 def test_zh_overrides_lower_count(self):
  self.assertEqual(choose([t('low','baseline',100),t('zh','ZH',101)],{'baseline':0,'ZH':999},0,102),'zh')
 def test_zh_overrides_aged_and_reserved_turn(self):
  self.assertEqual(choose([t('aged','baseline',0),t('zh','ZH',1000)],{'baseline':0,'ZH':999},3,1001),'zh')
 def test_evolution_validation_gets_no_highest_priority(self):
  self.assertEqual(choose([t('low','baseline',100),t('zh','ZH',101,'evolution_validation')],{'baseline':0,'ZH':999},0,102),'low')
 def test_other_groups_keep_exact_old_policy(self):
  ts=[t('a','baseline',0),t('b','full',400),t('c','local_memory',599)]
  for turn in range(20):
   for now in [600,601,900]:self.assertEqual(choose(ts,{'baseline':90,'full':10,'local_memory':0},turn,now),fair_choose(ts,{'baseline':90,'full':10,'local_memory':0},turn,now))
 def test_zh_does_not_consume_other_groups_oldest_turn(self):
  state={'turn':9,'non_zh_turn':3};granted(state,'ZH','ZH_first_solve',5)
  self.assertEqual(state['non_zh_turn'],3);self.assertEqual(choose([t('old','baseline',1),t('low','full',2)],{'baseline':99,'full':0},state['non_zh_turn'],3),'old')
 def test_legacy_fair_and_fifo_transition_common_order(self):
  ts=[t('a','baseline',0,version=None),t('z','ZH',1000)]
  self.assertEqual(select_ticket(ts,{'baseline':0,'ZH':999},{'turn':3},1001)[0],'a')
  self.assertEqual(select_ticket(ts,{}, {},1001,legacy='fifo'),('a','legacy_fifo_drain'))
 def test_metadata_separates_solve_from_evolution(self):
  with tempfile.TemporaryDirectory() as tmp:
   c=Path(tmp)/'maintenance/zh-v3/arms/full/train/task-1';c.mkdir(parents=True)
   p=c/'execution.json';p.write_text(json.dumps({'config':{'arm':'full'},'task':{'split':'train'},'purpose':'episode'}))
   self.assertEqual((metadata(c)['group'],metadata(c)['stage']),('ZH','solve'))
   p.write_text(json.dumps({'config':{'arm':'full'},'task':{'split':'development'},'purpose':'evaluation'}))
   self.assertEqual(metadata(c)['stage'],'evolution_validation')
 def order(self,which):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);gate=root/('episode-slots' if which=='execution' else 'website-cold-admission');gate.mkdir()
   if which=='execution':(root/'infrastructure-admission.json').write_text('{"max_desktops":1}')
   else:(gate/'settings.json').write_text('{"max_starting":1}')
   with (gate/('slot-0.lock' if which=='execution' else 'cold-0.lock')).open('a') as hold:
    fcntl.flock(hold,fcntl.LOCK_EX)
    ctx=mp.get_context('fork');q=ctx.Queue();ps=[ctx.Process(target=runner,args=(tmp,g,which,q)) for g in ['baseline','full','ZH']]
    for p in ps:p.start()
    deadline=time.time()+15
    while time.time()<deadline:
     if (gate/'queue').exists() and len(list((gate/'queue').glob('[!.]*')))>=3:break
     time.sleep(.02)
    else:raise AssertionError('tickets not all queued')
    fcntl.flock(hold,fcntl.LOCK_UN)
    order=[q.get(timeout=15) for _ in ps]
    for p in ps:p.join(10);self.assertEqual(p.exitcode,0)
   self.assertEqual(order,['ZH','baseline','full'])
   self.assertFalse(list((gate/'queue').glob('[!.]*')))
 def test_real_execution_flock_zh_first(self):self.order('execution')
 def test_real_web_cold_flock_zh_first(self):self.order('cold')
 def test_native_four_slots_and_exception_release(self):
  path=Path(__file__).parent/'jz_startup.py'
  if not path.exists():self.skipTest('school native adapter only')
  spec=importlib.util.spec_from_file_location('native',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);m.SLOTS=root/'cold';m.SETTINGS=root/'cold/settings.json';m.SLOTS.mkdir();m.SETTINGS.write_text('{"max_starting":4}');m.STOP=root/'STOP';m.is_osworld=lambda e:True;m.io_pressure_high=lambda:False;m.queue_marker=lambda w:None
   admission.effective_counts=lambda root:{}
   current=[0];peak=[0]
   async def job():
    async with m.reset_admission(object()):
     current[0]+=1;peak[0]=max(peak[0],current[0]);await asyncio.sleep(.05);current[0]-=1
   async def run():
    await asyncio.gather(*[job() for _ in range(8)])
    try:
     async with m.reset_admission(object()):raise RuntimeError('fixture')
    except RuntimeError:pass
   asyncio.run(run());self.assertEqual(peak[0],4);self.assertEqual(current[0],0)
   self.assertFalse(list((m.SLOTS/'queue').glob('[!.]*')))
if __name__=='__main__':unittest.main()

