"""Official-controller and verified-asset failure paths, no live requests/GUI."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'yz_source'))
from python.osworld_environment import OfficialDesktopAdapter, OSWorldInfrastructureError
from python.osworld_assets import fetch_asset, stage_asset, PREFIX, REVISION


def png():
    from PIL import Image
    out=io.BytesIO();Image.new('RGB',(20,20),'blue').save(out,format='PNG');return out.getvalue()


class Response:
    def __init__(self, data, *, encoded=False, wrong_hash=False, revision=REVISION):
        self.data=data;self.history=[]
        self.headers={'x-repo-commit':revision,'etag':hashlib.sha256(data if not wrong_hash else b'bad').hexdigest(),
                      'content-length':str(1 if encoded else len(data))}
        if encoded:self.headers['content-encoding']='gzip'
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def raise_for_status(self):pass
    def iter_content(self,n):yield self.data


class Session:
    def __init__(self,responses):self.responses=iter(responses);self.calls=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def get(self,url,**kwargs):
        self.calls.append((url,kwargs));response=next(self.responses)
        if isinstance(response,Exception):raise response
        return response


class OfficialInfrastructureTests(unittest.TestCase):
    def desktop(self, response):
        calls=[]
        def execute(command):calls.append(command);return response
        control=SimpleNamespace(execute_python_command=execute)
        def step(action,**kwargs):
            if action not in ('WAIT','DONE','FAIL'):control.execute_python_command(action)
            return {'screenshot':png()},0,action=='DONE',{}
        return SimpleNamespace(controller=control,step=step,reset=lambda **kwargs:{'screenshot':png()}),calls

    def test_official_step_and_grader_are_delegated(self):
        desktop,calls=self.desktop({'status':'success','returncode':0})
        desktop.evaluate=lambda:.75
        wrapper=OfficialDesktopAdapter(desktop)
        wrapper.reset();wrapper.step('pyautogui.click(1,2)',pause=.5)
        self.assertEqual(len(calls),1);self.assertEqual(wrapper.evaluate(),.75)
        self.assertTrue(wrapper.step('DONE',pause=0)[2]);self.assertEqual(len(calls),1)

    def test_missing_acknowledgement_and_nonzero_exit_do_not_replay(self):
        for response in (None,{}, {'status':'success','returncode':1}, {'returncode':True},
                         {'status':'error','returncode':0}):
            desktop,calls=self.desktop(response);original=desktop.controller.execute_python_command
            with self.assertRaises(OSWorldInfrastructureError):OfficialDesktopAdapter(desktop).step('pyautogui.click(1,2)')
            self.assertEqual(len(calls),1);self.assertIs(desktop.controller.execute_python_command,original)

    def test_missing_and_broken_png_are_engineering_errors(self):
        desktop,_=self.desktop({'returncode':0})
        for observation in ({}, {'screenshot':b'not png'}, {'screenshot':png()[:20]}):
            desktop.reset=lambda **kwargs:observation
            with self.assertRaises(OSWorldInfrastructureError):OfficialDesktopAdapter(desktop).reset()

    def test_compressed_length_is_bound_by_content_hash(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d);s=Session([Response(b'correct decoded content',encoded=True)])
            fetch_asset(PREFIX+'asset.txt',p/'blob',p/'record',session_factory=lambda:s)
            self.assertEqual((p/'blob').read_bytes(),b'correct decoded content')
            self.assertEqual(s.calls[0][1]['headers']['Accept-Encoding'],'identity')
            self.assertIn('huggingface.co',s.calls[0][0]);self.assertIn(REVISION,s.calls[0][0])

    def test_hash_revision_and_unencoded_length_remain_strict(self):
        for mode in ('hash','revision','length'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
                p=Path(d);r=Response(b'bytes',wrong_hash=mode=='hash',revision='wrong' if mode=='revision' else REVISION)
                if mode=='length':r.headers['content-length']='99'
                s=Session([r]*4)
                with self.assertRaises(RuntimeError):fetch_asset(PREFIX+'asset.txt',p/'blob',p/'record',session_factory=lambda:s)
                self.assertFalse((p/'blob').exists());self.assertFalse((p/'record').exists())
                self.assertEqual(len(s.calls),4)

    def test_official_network_failure_uses_same_revision_mirror(self):
        import requests
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d);s=Session([requests.ConnectionError('unreachable')]*2+[Response(b'asset')])
            fetch_asset(PREFIX+'asset.txt',p/'blob',p/'record',session_factory=lambda:s)
            self.assertEqual(len(s.calls),3);self.assertIn('hf-mirror.com',s.calls[-1][0])
            self.assertEqual(json.loads((p/'record').read_text())['revision'],REVISION)

    def test_cache_reuse_and_corruption_repair_are_atomic(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as d:
            p=Path(d);s=Session([Response(b'asset'),Response(b'asset')]);url=PREFIX+'asset.txt'
            stage_asset(url,p/'target',p/'cache',session_factory=lambda:s)
            stage_asset(url,p/'target2',p/'cache',session_factory=lambda:s)
            self.assertEqual(len(s.calls),1)
            name=hashlib.sha256(url.encode()).hexdigest();(p/'cache'/name).write_bytes(b'corrupt')
            stage_asset(url,p/'target3',p/'cache',session_factory=lambda:s)
            self.assertEqual((p/'target3').read_bytes(),b'asset');self.assertEqual(len(s.calls),2)
            self.assertEqual(len(list((p/'cache').glob('*.invalid-*'))),2)


if __name__=='__main__':unittest.main()
