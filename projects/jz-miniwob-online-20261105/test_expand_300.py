import json,sys,tempfile,threading,types,unittest,os,sqlite3
from contextlib import closing
from pathlib import Path
import expand_300

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'JZ' if (ROOT.parent/'JZ').exists() else ROOT/'runtime'
sys.path[:0]=[str(SOURCE/'ablation/online'),str(SOURCE/'yz_source')]
from plan import build_manifest,tasks


class ExpansionTests(unittest.TestCase):
    @unittest.skipIf(os.name=='nt','Native budget flock is validated on Linux deployment')
    def test_budget_tripling_preserves_settled_and_reserved_rows_and_enforces_300(self):
        from python.shared_budget import SharedBudget
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger=Path(temp)/'budget.sqlite';cfg={'path':str(ledger),'bucket':'ablation','total_limit_cny':100,'bucket_limit_cny':100}
            meter=SharedBudget(cfg);one=meter.reserve('synthetic',2);meter.settle(one,1);meter.reserve('synthetic',3);meter.close()
            with closing(sqlite3.connect(ledger)) as db:before=db.execute('select * from calls order by id').fetchall()
            transition=expand_300.increase_budget(cfg);self.assertEqual(transition['preserved_call_rows'],2)
            with closing(sqlite3.connect(ledger)) as db:self.assertEqual(before,db.execute('select * from calls order by id').fetchall())
            expanded=SharedBudget(dict(cfg,total_limit_cny=300,bucket_limit_cny=300))
            try:
                expanded.reserve('synthetic',296)
                with self.assertRaises(ValueError):expanded.reserve('synthetic',.01)
            finally:expanded.close()

    def test_original_prefix_and_validation_are_preserved(self):
        original=build_manifest();new=expand_300.expanded_manifest(original,tasks)
        self.assertEqual(new['tasks'][:100],original['tasks'])
        self.assertEqual(new['checkpoints'][:9],original['checkpoints'])
        self.assertEqual(len(new['tasks']),300)
        self.assertEqual([c['after_episode'] for c in new['checkpoints']],list(range(10,300,10)))
        self.assertEqual(original['per_arm'],100)

    def test_continuation_learns_100_before_101_and_never_reruns_old_tasks(self):
        manifest=expand_300.expanded_manifest(build_manifest(),tasks)
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root=Path(temp);a=root/'arms/full';a.mkdir(parents=True)
            state={'status':'completed','results':[{'index':i,'task_id':manifest['tasks'][i-1]['id']} for i in range(1,101)],
                   'updates':[{} for _ in range(9)]}
            (a/'status.json').write_text(json.dumps(state))
            version=[9];learned=[];executed=[];lock=threading.Lock()
            def read(p):return json.loads(p.read_bytes())
            def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v))
            def evolve(root,plan,manifest,arm,checkpoint,current,sources):
                end=checkpoint['after_episode'];self.assertEqual(len(read(a/'status.json')['results']),end)
                self.assertEqual([int(p.parent.name) for p in sources],list(range(end-9,end+1)))
                learned.append(end);version[0]+=1;return {'published':True}
            def episode(root,plan,arm,job,current,out):
                index=int(out.name);self.assertGreater(index,100);self.assertEqual(current['config']['version_id'],(index-1)//10)
                with lock:executed.append(index)
                return {'official_score':1}
            native=types.SimpleNamespace(read=read,save=save,check_stop=lambda r:None,evolve=evolve,episode=episode,
                cli=lambda *args:{'registry_version_id':str(version[0]),'config':{'version_id':version[0]}})
            expand_300.continue_arm(native,root,{},manifest,'full')
            self.assertEqual(sorted(executed),list(range(101,301)))
            self.assertEqual(learned,list(range(100,300,10)))
            result=read(a/'status.json');self.assertEqual(len(result['results']),300);self.assertEqual(len(result['updates']),29)


if __name__=='__main__':unittest.main()
