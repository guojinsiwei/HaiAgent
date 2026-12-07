import json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
import resume_300

ROOT=Path(__file__).resolve().parent


class ResumeTests(unittest.TestCase):
    def test_preserves_scores_retries_learning_and_reaches_300(self):
        class Stop(BaseException):pass
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            root=Path(temp);d=root/'arms/full';d.mkdir(parents=True)
            manifest={'tasks':[{'id':str(i)} for i in range(1,301)],
                      'checkpoints':[{'after_episode':i} for i in range(10,300,10)]}
            old={'status':'stopped','results':[{'index':i,'task_id':str(i),'official_score':1} for i in range(1,11)],'updates':[]}
            (d/'status.json').write_text(json.dumps(old));(d/'updates/10').mkdir(parents=True)
            version=[0];attempts=[];executed=[]
            def read(path):return json.loads(path.read_bytes())
            def save(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
            def evolve(root,plan,manifest,arm,checkpoint,current,sources):
                attempts.append(checkpoint['after_episode'])
                if len(attempts)==1:raise Stop('model transport failed')
                return {'published':False,'workflow_changed':False}
            def episode(root,plan,arm,job,current,out):executed.append(int(out.name));return {'official_score':0}
            native=types.SimpleNamespace(read=read,save=save,cli=lambda *args:{'registry_version_id':'base','config':{'version_id':'base'}},
                evolve=evolve,episode=episode)
            with patch.dict(sys.modules,{'python.runtime':types.SimpleNamespace(RunStop=Stop)}),patch('resume_300.time.sleep'):
                resume_300.run_arm(native,root,{},manifest,'full')
            state=read(d/'status.json')
            self.assertEqual(state['status'],'completed');self.assertEqual(len(state['results']),300)
            self.assertEqual(sum(r['official_score'] for r in state['results']),10)
            self.assertEqual(set(executed),set(range(11,301)))
            self.assertEqual(attempts[:2],[10,10]);self.assertEqual(len(state['updates']),29)
            self.assertTrue(any((d/'interrupted-updates').iterdir()))


if __name__=='__main__':unittest.main()
