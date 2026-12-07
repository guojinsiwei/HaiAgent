"""The seven upstream architectures, mapped to one shared GUI action loop.

Counts and topologies follow _mgsm/mgsm_prompt.py: five self-consistency
proposals, up to five critiques, three debaters/two rounds, four QD alternatives,
and a router over three specialists plus the generalist fallback.
"""
from copy import deepcopy
from textwrap import indent


_PRELUDE = '''def run(task, ctx):
    action_schema = {'type': 'object', 'required': ['action'], 'properties': {'thinking': {'type': 'string'}, 'action': {'type': 'object'}}}
    def ask(role, obs, instruction, details='', schema=None):
        content = 'Task: ' + task['instruction'] + '\\nHistory: ' + str(obs.get('history', [])) + '\\nFeedback: ' + str(obs.get('feedback', '')) + '\\n' + instruction + '\\n' + str(details)
        return ctx.llm(role, [{'role': 'user', 'content': content}], images=[obs['screenshot']], response_schema=schema or action_schema)
    obs = ctx.observe()
    while True:
'''
_TAIL = '''
        action = decision['action']
        if action.get('type') == 'finish':
            ctx.finish(action.get('answer'))
            return
        obs = ctx.act(action)
'''


def _code(body):
    return _PRELUDE + indent(body.strip(), '        ') + _TAIL


_INITIAL = [
    {
        "name": "Chain-of-Thought",
        "thought": "A single controller reasons from the current screenshot and public feedback before each action.",
        "code": _code('''
decision = ask('Chain-of-Thought Agent', obs, 'Reason step by step about the screenshot and propose the next GUI action.')
'''),
    },
    {
        "name": "Self-Consistency with Chain-of-Thought",
        "thought": "Five independent reasoning proposals on the same screenshot are combined by majority agreement before one action is executed.",
        "code": _code('''
proposals = []
for index in range(5):
    proposals.append(ask('Chain-of-Thought Agent ' + str(index + 1), obs, 'Independently reason about the screenshot and propose the next action.'))
decision = ask('Self-Consistency Voter', obs, 'Compare the five proposals and select the majority-agreed legal action; break ties using screenshot evidence. Return action.', proposals)
'''),
    },
    {
        "name": "Self-Refine (Reflexion)",
        "thought": "An actor proposes an action, a critic checks it against the screenshot and feedback, and the actor refines it before execution.",
        "code": _code('''
decision = ask('Chain-of-Thought Agent', obs, 'Reason about the screenshot and propose the next GUI action.')
attempts = []
for attempt in range(5):
    critique = ask('Critic Agent', obs, 'Critique this proposed action. Return feedback and boolean correct; approve only when grounded in this screenshot.', decision, {'type': 'object', 'properties': {'feedback': {'type': 'string'}, 'correct': {'type': 'boolean'}}})
    if critique.get('correct') is True or critique.get('correct') == 'True':
        break
    attempts.append({'proposal': decision, 'critique': critique})
    decision = ask('Chain-of-Thought Agent', obs, 'Reflect on previous proposals and critic feedback; revise the next action.', attempts)
'''),
    },
    {
        "name": "LLM Debate",
        "thought": "Three GUI specialists exchange proposals in two rounds; a final decision agent selects one action without executing alternatives.",
        "code": _code('''
roles = ['GUI Navigation Expert', 'Interaction Safety Expert', 'Workflow Expert']
previous = []
for debate_round in range(2):
    current = []
    for role in roles:
        current.append(ask(role, obs, 'Propose the next action. In the second round revise your view using the previous round debate; no alternative is executed.', previous))
    previous = current
decision = ask('Final Decision Agent', obs, 'Compare the final debate proposals with the screenshot and choose one next action.', previous)
'''),
    },
    {
        "name": "Step-back Abstraction",
        "thought": "A principle agent identifies interface constraints and task-level principles, then a controller grounds one action in those principles and the screenshot.",
        "code": _code('''
principles = ask('Principle Agent', obs, 'Step back: identify interface conventions, task dependencies and completion criteria. Return principles.', '', {'type': 'object', 'properties': {'principles': {'type': 'string'}}})
decision = ask('Chain-of-Thought Agent', obs, 'Use these principles and screenshot evidence to propose the next GUI action.', principles)
'''),
    },
    {
        "name": "Quality-Diversity",
        "thought": "A controller constructs four diverse action proposals conditioned on earlier proposals, then a decision agent selects one grounded action.",
        "code": _code('''
proposals = [ask('Chain-of-Thought Agent', obs, 'Reason about the current screenshot and propose a next action.')]
for attempt in range(3):
    proposals.append(ask('Chain-of-Thought Agent', obs, 'Propose a different promising way to advance the task, using prior proposals for diversity.', proposals))
decision = ask('Final Decision Agent', obs, 'Compare the four diverse proposals and choose one legal next action grounded in the screenshot.', proposals)
'''),
    },
    {
        "name": "Dynamic Assignment of Roles",
        "thought": "A router selects a navigation, text-editing, or workflow specialist at every step; unrecognized routing uses a helpful-assistant fallback.",
        "code": _code('''
routing = ask('Routing Agent', obs, 'Choose the next expert: GUI Navigator, Text Editor, or Workflow Planner. Return choice.', '', {'type': 'object', 'properties': {'choice': {'type': 'string'}}})
choice = str(routing.get('choice', '')).lower()
if 'navigator' in choice:
    role = 'GUI Navigator'
elif 'editor' in choice:
    role = 'Text Editor'
elif 'planner' in choice:
    role = 'Workflow Planner'
else:
    role = 'Helpful Assistant'
decision = ask(role, obs, 'Use your expertise to reason from the screenshot and propose the next GUI action.')
'''),
    },
]


def get_init_archive():
    """Return independent records, avoiding the upstream shared-dict mutation."""
    return deepcopy(_INITIAL)
