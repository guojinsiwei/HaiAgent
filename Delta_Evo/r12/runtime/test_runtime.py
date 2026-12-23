"""Compile a fixture policy, then exercise it with Delta's native SemanticPlanner."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from build12 import DELTA, HERE, build, encode, sha, sums


class RuntimeTest(unittest.TestCase):
    def test_release(self):
        model = dict(weights=dict(goal_change=1, goal_inspect=1, goal_unknown=1),
                     min_similarity=0.95, clusters=[
                         dict(id='inspect', center={'goal_inspect': 1},
                              steps=['recall', 'challenge', 'deepen', 'execute_2', 'reassess']),
                         dict(id='change', center={'goal_change': 1},
                              steps=['decompose', 'propose', 'switch', 'execute_2', 'reassess']),
                         dict(id='start', phase='opening', center={'goal_change': 1},
                              steps=['challenge', 'deepen', 'execute_2', 'reassess']),
                         dict(id='pivot', phase='opening', center={'goal_inspect': 1},
                              steps=['propose', 'switch', 'execute_4']),
                         dict(id='native', center={'goal_unknown': 1}, steps=[],
                              training_only='excluded-training-metadata')
                     ])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            file, out = path/'model.json', path/'bundle'
            file.write_bytes(json.dumps(model).encode())
            args = file, DELTA/'.test-base', DELTA/'workflow10.mjs', HERE.parent/'features.mjs', out
            manifest = build(*args)
            tree = out/'frozen_delta'
            self.assertEqual(47, len(sums(tree)))
            self.assertEqual(manifest['source'], sha(encode(sums(tree)).encode()))
            self.assertEqual(manifest['policy_sha256'], sha((out/'policy.json').read_bytes()))
            self.assertNotIn(b'excluded-training-metadata', (tree/'selector12.mjs').read_bytes())
            with self.assertRaisesRegex(ValueError, 'new output'):
                build(*args)
            # DSH's user-message constructor is only reached during submission.
            # Keep that external dependency inert in the isolated test directory.
            llm = path/'node_modules'/'@deepseek-ai'/'dsh-llm'
            llm.mkdir(parents=True)
            (llm/'package.json').write_bytes(b'{"type":"module","exports":"./index.mjs"}')
            (llm/'index.mjs').write_bytes(b'export function createUserMessage(){throw Error("unexpected submission")}')
            (out/'workspace').mkdir()
            subprocess.run(['node', '--test', str(HERE/'check_runtime.mjs')], check=True,
                           env={**os.environ, 'TEST_R12':str(out)})
            names = json.loads(subprocess.check_output(['node', '--input-type=module', '-e',
                "import {FEATURE_NAMES} from './features.mjs';console.log(JSON.stringify(FEATURE_NAMES))"],
                cwd=tree))
            x = ''.join('1' if n=='goal_change' else '0' for n in names)
            data = dict(features=names, source={'features.mjs':manifest['files']['features.mjs']},
                        rows=[dict(domain='synthetic',points=[dict(kind='view',x=x),
                                                            dict(kind='fork',x=x,phase='opening')])])
            path = path/'contexts.json'
            path.write_bytes(encode(data).encode())
            replay = json.loads(subprocess.check_output(['node', str(HERE/'verify12.mjs'),str(out),str(path)]))
            self.assertEqual(replay['matches'],{'change':{'view':1},'start':{'fork':1}})


if __name__ == '__main__':
    unittest.main()
