"""Validate the entire current-turn envelope, without selecting/truncating steps."""
import re


def validate_turn(native):
    blocks = list(re.finditer(r'^```(?:python|code)?[ \t]*\r?\n.*?^```[ \t]*(?:\r?\n|\Z)',
                              native, re.M | re.S))
    if len(blocks) != 1:
        raise ValueError('single turn requires exactly one GUI code block')
    block = blocks[0]
    if native[block.end():].strip():
        raise ValueError('current turn must end after its GUI block; no future rollout or trailing text')
    prefix = native[:block.start()]
    for name in ('Observation', 'Thought', 'Action'):
        count = len(re.findall(r'^##[ \t]+'+name+r'[ \t]*:?[ \t]*\r?$', prefix, re.M))
        if (name == 'Action' and count != 1) or (name != 'Action' and count > 1):
            raise ValueError('duplicate or missing current-turn '+name+' section')
    if len(re.findall(r'^#[ \t]+Step\b', prefix, re.M)) > 1:
        raise ValueError('multiple step envelopes in a single prediction')


TURN_POLICY = '''
This API call is ONE turn in a real screenshot/action loop. You are not simulating
an episode or writing a tutorial transcript. Return one current Semantic object,
one current Observation/Thought/Action response and one GUI code block, then END
the response immediately after the closing code fence. Do not write Step 2/3,
another Semantic block, imagined screenshots, assumed search results, or later
actions as if they happened. A route's steps may describe future intentions, but
these intentions are not observations or actions to execute in this response.
Choose only the immediate action justified by the screenshots actually supplied.
If a subsequent operation needs a new screen, return now and wait for the next
real observation. Put any genuine final answer before Action, never after code.
'''
