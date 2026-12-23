"""Temporary fake environments only. No benchmark grading or model calls."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from delta2_evo.run_job import run_job, run_study
from delta2_evo.datasets.build import ROOT


class Dispatch(unittest.TestCase):
    def test_abort_before_grading_and_clean_resume(self):
        dirs = []
        def stopped(**kw):
            dirs.append(kw['directory'])
            self.assertEqual(kw['job']['policy'], json.loads(kw['evo_policy'].read_bytes()))
            self.assertFalse((kw['directory'] / "run.json").exists())
            return False

        def environment(job, output, scratch, solve, **assets):
            self.assertFalse(scratch.exists())
            if not solve({'image': 'fake'}):
                raise RuntimeError('offline interruption')
            self.fail('unexpected grading')

        with tempfile.TemporaryDirectory() as tmp, patch('delta2_evo.run_job.evaluate', environment):
            study = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, 'Cohort incomplete') as ctx:
                run_study(study, stopped)
            self.assertIn('offline interruption', str(ctx.exception.__cause__))
            self.assertFalse((study / 'coordinator-active').exists())
            job = json.loads((study / 'pending.json').read_bytes())[0]
            with self.assertRaisesRegex(RuntimeError, 'offline interruption'):
                run_job(study, job['id'], stopped)
            self.assertEqual(len(set(dirs)), 2)
            self.assertTrue(all(d.is_dir() for d in dirs))
            self.assertFalse(any((study / 'results').iterdir()))

    def test_plan_is_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ['node', str(ROOT.parent / 'evolution/cli.mjs'), str(ROOT / 'pilot.json'), tmp]
            subprocess.run(args, check=True, capture_output=True)
            plan = Path(tmp) / 'plan.json'
            plan.write_bytes(b'{}')
            result = subprocess.run(args, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Changed study artifact', result.stderr)
