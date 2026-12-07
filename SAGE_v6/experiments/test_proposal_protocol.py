import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import dataclass
from proposal_protocol import generate


@dataclass
class Reply:
    text: str
    input_tokens: int | None = 10
    output_tokens: int | None = 5
    finish: str = 'stop'


class Actor:
    def __init__(self, replies):self.replies=iter(replies);self.states=[]
    def complete(self, role, state, images):
        self.states.append(state)
        reply=next(self.replies)
        if isinstance(reply,Exception):raise reply
        return reply


class ProposalTests(unittest.TestCase):
    def run_generator(self, actor, directory):
        def save(path,value):path.write_text(json.dumps(value))
        def validate(value):
            if value != {'valid':True}:raise ValueError('local branch must address an existing node')
        return generate(actor,{'parent':{'valid':True}},[],json.loads,validate,save,Path(directory))

    def test_precise_error_corrects_known_candidate_with_all_attempts_retained(self):
        actor=Actor([Reply('{"workflow":{},"hypothesis":"change"}'),
                     Reply('{"workflow":{"valid":true},"hypothesis":"change"}')])
        with tempfile.TemporaryDirectory() as directory:
            self.run_generator(actor,directory)
            self.assertIn('local branch',actor.states[1]['validation_feedback'])
            self.assertEqual(len(list(Path(directory).glob('proposal-reply-*.json'))),2)
            self.assertTrue((Path(directory)/'proposal.json').exists())

    def test_persistent_invalid_candidate_has_exactly_three_known_requests(self):
        actor=Actor([Reply('{}')]*4)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):self.run_generator(actor,directory)
            self.assertEqual(len(actor.states),3)
            self.assertFalse((Path(directory)/'proposal.json').exists())

    def test_unknown_usage_never_retries(self):
        actor=Actor([Reply('{}',None,None),Reply('{}')])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):self.run_generator(actor,directory)
            self.assertEqual(len(actor.states),1)

    def test_second_request_transport_error_overrides_first_known_usage(self):
        actor=Actor([Reply('{}'),TimeoutError('private transport detail')])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(TimeoutError):self.run_generator(actor,directory)
            error=json.loads((Path(directory)/'proposal-error.json').read_text())
            self.assertFalse(error['usage_known'])
            self.assertNotIn('private',error['detail'])
            self.assertEqual(len(actor.states),2)


if __name__ == '__main__':unittest.main()
