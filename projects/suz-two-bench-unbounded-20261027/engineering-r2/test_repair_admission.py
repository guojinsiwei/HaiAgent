import pathlib,tempfile,json,unittest
from repair_admission import apply_validated_plan,effective_release
class Tests(unittest.TestCase):
 def fixture(self):
  t=tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).resolve().parent);self.addCleanup(t.cleanup);p=pathlib.Path(t.name);q=p/'queue';q.mkdir();old=p/'old';old.mkdir();release=p/'repair/opencua-r1';release.mkdir(parents=True)
  (q/'control').mkdir();plan=dict(release=str(release),revision='r2',target_tasks=['asm/osworld/a'],same_cause_failures=True);(q/'control/engineering-repair-plan.json').write_text(json.dumps(plan))
  jobs=[dict(method='asm',benchmark='osworld',task='a'),dict(method='asm',benchmark='osworld',task='b'),dict(method='suz',benchmark='osworld',task='c'),dict(method='vlaa_gui',benchmark='osworld',task='d')]
  state=dict(rows={'0':dict(stage='engineering_failure',error='transport failed'),'1':dict(stage='running',pid=123),'2':dict(stage='pending'),'3':dict(stage='pending')})
  return q,old,release,jobs,state
 def test_no_admission_before_validation_passes(self):
  q,old,r,j,s=self.fixture();self.assertEqual(apply_validated_plan(q,j,s,old),0);self.assertEqual(s['rows']['0']['stage'],'engineering_failure')
 def test_failed_and_pending_only_active_task_and_suz_unchanged(self):
  q,old,r,j,s=self.fixture();(r.parent/'validated.json').write_text('{"passed":true}')
  self.assertEqual(apply_validated_plan(q,j,s,old),2);self.assertEqual(s['rows']['0']['stage'],'pending');self.assertEqual(s['rows']['1'],dict(stage='running',pid=123));self.assertEqual(s['rows']['2'],dict(stage='pending'))
  self.assertEqual(effective_release(q,j[0],old),r.resolve());self.assertEqual(effective_release(q,j[1],old),old)
  self.assertTrue((q/'engineering-repair-history/r2/0.json').exists())
 def test_same_revision_failure_is_not_replayed_indefinitely(self):
  q,old,r,j,s=self.fixture();(r.parent/'validated.json').write_text('{"passed":true}');apply_validated_plan(q,j,s,old)
  s['rows']['0'].update(stage='engineering_failure',error='transport failed again')
  self.assertEqual(apply_validated_plan(q,j,s,old),0);self.assertEqual(s['rows']['0']['stage'],'engineering_failure')
if __name__=='__main__':unittest.main(verbosity=2)
