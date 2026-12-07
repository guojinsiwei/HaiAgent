import pathlib,subprocess,tempfile,types,unittest
from unittest.mock import Mock
from web_cleanup import close_desktop

class Cleanup(unittest.TestCase):
 def test_stubborn_process_killed_and_repeat_safe(self):
  with tempfile.TemporaryDirectory() as directory:
   process=Mock();process.poll.return_value=None
   process.wait.side_effect=[subprocess.TimeoutExpired(['fluxbox'],10),0]
   env=types.SimpleNamespace(directory=pathlib.Path(directory),browser=None,playwright=None,processes=[process])
   close_desktop(env);close_desktop(env)
   process.terminate.assert_called_once();process.kill.assert_called_once()
   self.assertEqual(env.processes,[])
 def test_closed_event_loop_does_not_replace_result(self):
  with tempfile.TemporaryDirectory() as directory:
   env=types.SimpleNamespace(directory=pathlib.Path(directory),browser=Mock(),playwright=Mock(),processes=[])
   env.browser.contexts=[];env.browser.close.side_effect=RuntimeError('Event loop closed')
   env.playwright.stop.side_effect=RuntimeError('already stopped')
   result=env.directory/'result.json';result.write_text('{"official_score":1}')
   close_desktop(env);close_desktop(env)
   self.assertEqual(result.read_text(),'{"official_score":1}')
   self.assertTrue((env.directory/'desktop-cleanup-errors.jsonl').exists())
if __name__=='__main__':unittest.main()
