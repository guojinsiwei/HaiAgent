import copy,json,tempfile,threading,time,types,unittest
from pathlib import Path
from unittest.mock import patch
import parallel_run

ROOT=Path(__file__).resolve().parent


class ParallelTests(unittest.TestCase):
    def test_two_slots_preserve_batch_barrier_existing_results_and_version_inheritance(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root=Path(tmp);arm='full';a=root/'arms'/arm;a.mkdir(parents=True)
            tasks=[{'id':str(i)} for i in range(1,21)]
            initial={'results':[{'index':i,'task_id':str(i)} for i in range(1,4)],'updates':[]}
            (a/'status.json').write_text(json.dumps(initial));(a/'episodes/004').mkdir(parents=True)
            lock=threading.Lock();active=[0];peak=[0];version=[0];new=[];adopted=[]
            def read(p):return json.loads(p.read_bytes())
            def save(p,value):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
            def episode(root,plan,arm,job,current,out):
                with lock:
                    active[0]+=1;peak[0]=max(peak[0],active[0]);new.append(int(job['id']))
                self.assertEqual(current['config']['version_id'],0 if int(job['id'])<=10 else 1)
                time.sleep(.005)
                with lock:active[0]-=1
                return {'official_score':1}
            def adopt(native,root,plan,arm,job,current,out,handover):
                adopted.append(int(job['id']));return {'official_score':1}
            def evolve(root,plan,manifest,arm,checkpoint,current,sources):
                self.assertEqual(len(read(a/'status.json')['results']),10)
                self.assertEqual(set(new),set(range(5,11)))
                self.assertEqual([int(p.parent.name) for p in sources],list(range(1,11)))
                version[0]+=1;return {'published':True}
            native=types.SimpleNamespace(read=read,save=save,check_stop=lambda r:None,episode=episode,evolve=evolve,
                cli=lambda *args:{'registry_version_id':str(version[0]),'config':{'version_id':version[0]}})
            with patch.object(parallel_run,'adopted_episode',side_effect=adopt):
                parallel_run.run_arm(native,root,{}, {'tasks':tasks,'checkpoints':[{'after_episode':10}]},arm,{})
            self.assertEqual(peak[0],2);self.assertEqual(adopted,[4]);self.assertEqual(set(new),set(range(5,21)))
            state=read(a/'status.json');self.assertEqual([r['index'] for r in state['results']],list(range(1,21)))
            self.assertEqual(state['status'],'completed')

    def test_no_managers_retired_while_original_worker_is_live(self):
        handover={'workers':{'out':123},'suspended_managers':[124]}
        with patch.object(parallel_run,'alive',return_value=True),patch.object(parallel_run.os,'kill') as kill:
            self.assertFalse(parallel_run.retire_old_managers(handover));kill.assert_not_called()


if __name__=='__main__':unittest.main()
