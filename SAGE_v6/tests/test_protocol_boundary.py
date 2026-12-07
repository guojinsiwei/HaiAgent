import importlib
import json
from pathlib import Path
import unittest
from functools import partial
from hashlib import sha256
from test_workflow import png

name = 'sage5' if (Path(__file__).resolve().parents[1]/'src/sage5').is_dir() else 'sage6'
core = importlib.import_module(name+'.core')
roles = importlib.import_module(name+'.roles')
actions = importlib.import_module(name+'.actions')
runtime = importlib.import_module(name+'.runtime')
workflow = importlib.import_module(name+'.workflow')


class ProtocolBoundaryTests(unittest.TestCase):
    def test_json_survives_prose_and_nonexecuted_action_fence(self):
        value = {'progress':True, 'replan':False, 'evidence':'visible', 'checkpoints':[]}
        text = 'Observation\n```python\naction={"kind":"click"}\n```\n```json\n'+json.dumps(value)+'\n```'
        self.assertEqual(core.object_reply(text), value)
        self.assertEqual(core.object_reply('I need to inspect.\n{"inspect":"f"}'), {'inspect':'f'})

    def test_ambiguous_malformed_duplicate_objects_rejected(self):
        for text in ['{"a":1}{"a":2}', '{"a":1,"a":2}', '```json\n{"a":1}', '{"a":bad}']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                core.object_reply(text)

    def check(self, value, mode='completion', shown=('now',)):
        roles.validate_review(value,criterion_count=1,available_frames=['now','old'],
                              shown_frames=set(shown),current_frame='now',mode=mode)

    def verdict(self, satisfied=False, frames=None, accept=False, **extra):
        return dict(accept=accept,evidence='visible proof',checks=[dict(criterion=0,
            satisfied=satisfied,evidence='visible proof',frames=frames or [],**extra)])

    def test_negative_evidence_does_not_need_fabricated_frame(self):
        self.check(self.verdict())
        with self.assertRaises(ValueError):self.check(self.verdict(accept=True))

    def test_infeasible_requires_explicit_proved_blocker(self):
        self.check(self.verdict(frames=['now'],accept=True,blocked=True), 'infeasibility')
        with self.assertRaises(ValueError):self.check(self.verdict(frames=['now'],accept=True), 'infeasibility')
        with self.assertRaises(ValueError):self.check(self.verdict(accept=True,blocked=True), 'infeasibility')
        with self.assertRaises(ValueError):self.check(self.verdict(True,['now'],True,blocked=True), 'infeasibility')

    def test_unseen_retained_frame_requests_pixels_unknown_frame_rejected(self):
        with self.assertRaises(roles.EvidenceNeeded):self.check(self.verdict(True,['old'],True))
        with self.assertRaises(ValueError):self.check(self.verdict(True,['invented'],True))
        self.check(self.verdict(True,['now','old'],True), shown=['now','old'])
        with self.assertRaisesRegex(ValueError,'current_frame_id=now'):
            self.check(self.verdict(True,['old'],True), shown=['now','old'])

    def test_phase_echo_only_normalized_if_request_matches(self):
        v=self.verdict();v.update(phase='review',mode='completion')
        self.assertEqual(roles.normalize_reply('critic',v,dict(phase='review',mode='completion')), self.verdict())
        self.assertIn('mode',roles.normalize_reply('critic',v,dict(phase='review',mode='infeasibility')))

    def test_wait_and_final_terminal_sequence_preserve_order(self):
        result=actions.parse_sequence('computer.wait(seconds=4)',png())
        self.assertEqual(result[0].args, {'seconds':4})
        result=actions.parse_sequence('pyautogui.press("escape")\ncomputer.terminate(status="success",answer="done")',png())
        self.assertEqual([a.kind for a in result], ['press','done'])
        with self.assertRaises(ValueError):
            actions.parse_sequence('computer.terminate(status="success")\npyautogui.press("escape")',png())

    def test_conflicting_action_drafts_remain_rejected(self):
        with self.assertRaises(ValueError):
            actions.parse_sequence('```python\npyautogui.click(1,1)\n```\nCorrected:\n```python\npyautogui.click(2,2)\n```',png())
        with self.assertRaises(ValueError):actions.parse_sequence('pyautogui.dragTo=None',png())

    def test_false_criteria_placeholder_is_removed_but_verdict_is_never_invented(self):
        criterion=dict(requirement='original',target='target',check='visible',blocked=False)
        value=roles.normalize_reply('critic',{'criteria':[criterion]},{'phase':'criteria'})
        roles.validate_criteria(value)
        self.assertNotIn('blocked',value['criteria'][0])
        criterion['blocked']=True
        with self.assertRaises(ValueError):
            roles.validate_criteria(roles.normalize_reply('critic',{'criteria':[criterion]},{'phase':'criteria'}))

    def test_type_alias_preserves_literal_sequence(self):
        result=actions.parse_sequence('pyautogui.click(2,2)\npyautogui.type("=SUM(B2:B10)", interval=0.01)\npyautogui.press("enter")',png())
        self.assertEqual([a.kind for a in result],['click','type','press'])
        self.assertEqual(result[1].args,{'text':'=SUM(B2:B10)'})

    def test_actual_pixels_are_supplied_before_reconsidering_verdict(self):
        from PIL import Image
        from io import BytesIO
        stream=BytesIO();Image.new('RGB',(32,32),'red').save(stream,format='PNG')
        old, current = stream.getvalue(), png()
        stream=BytesIO();Image.new('RGB',(32,32),'green').save(stream,format='PNG');second=stream.getvalue()
        second_id=sha256(second).hexdigest()
        old_id, current_id = sha256(old).hexdigest(), sha256(current).hexdigest()
        class Model:
            def __init__(self):self.requests=[]
            def complete(self, role, state, images):
                self.requests.append(images)
                value=dict(accept=True,evidence='observed',checks=[dict(criterion=0,satisfied=True,
                    evidence='observed',frames=[old_id,current_id] + ([second_id] if len(self.requests)>1 else []))])
                return core.Reply(json.dumps(value),1,1)
        model=Model();episode=runtime.Episode('task',None,model,workflow.default_workflow(),core.Settings(),None)
        episode.frame=current;episode.frame_id=current_id;episode.archive.append((old_id,old));episode.archive.append((second_id,second))
        shown={current_id}
        def validate(value):
            roles.validate_review(value,criterion_count=1,available_frames=[old_id,second_id],
                shown_frames=episode.critic_shown if name=='sage6' else shown,current_frame=current_id)
        validator=validate if name=='sage6' else partial(roles.validate_review,
            criterion_count=1,available_frames=[old_id,second_id],shown_frames=shown,current_frame=current_id)
        value=episode.structured('critic',dict(phase='review',mode='completion'),validator)
        self.assertTrue(value['accept']);self.assertEqual(len(model.requests),3)
        self.assertIn(current_id, model.requests[0][0][0])
        self.assertIn(old,[image for label,image in model.requests[1]])
        self.assertIn(old,[image for label,image in model.requests[2]])
        self.assertIn(second,[image for label,image in model.requests[2]])
        self.assertEqual(episode.result.project_calls,3)


if __name__ == '__main__':unittest.main()
