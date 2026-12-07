import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from training_resume import reuse


class ResumeTests(unittest.TestCase):
    def setup(self, directory):
        root=Path(directory);source=root/'history';source.mkdir()
        (source/'result.json').write_text('{"original":true}')
        row=dict(source=str(source),policy_id='p',sha256={'result.json':hashlib.sha256((source/'result.json').read_bytes()).hexdigest()})
        (root/'resume-training.json').write_text(json.dumps({'task':row}))
        return root,source,dict(split='train',task={'id':'task'},arm='v6',out='learning/new')

    def test_training_reuse_is_explicit_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as directory:
            root,source,job=self.setup(directory);seen=[]
            save=lambda p,v:p.write_text(json.dumps(v))
            self.assertTrue(reuse(root,job,'p',lambda *args:seen.append(args),save))
            self.assertEqual((root/job['out']/'result.json').read_bytes(),(source/'result.json').read_bytes())
            self.assertTrue((root/job['out']/'import-provenance.json').exists())
            self.assertEqual(len(seen),1)

    def test_never_reuses_validation_test_or_different_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            root,source,job=self.setup(directory)
            for split,identity in [('validation','p'),('test','p'),('train','changed')]:
                self.assertFalse(reuse(root,dict(job,split=split),identity,None,None))
            self.assertFalse((root/job['out']).exists())

    def test_changed_source_rejected_before_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root,source,job=self.setup(directory);(source/'result.json').write_text('{}')
            with self.assertRaises(ValueError):reuse(root,job,'p',None,None)
            self.assertFalse((root/job['out']).exists())


if __name__=='__main__':unittest.main()
