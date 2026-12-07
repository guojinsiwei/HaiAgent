"""Deterministic test double. It has no model endpoint and produces no scientific results."""
import ast
import json
import re


FIXTURE_CODE = '''def run(task, ctx):
    observation = ctx.observe()
    while True:
        proposal = ctx.llm('GUI Navigator', [{'task': task, 'observation': observation}],
            images=[observation['screenshot']], response_schema={'action': 'object'})
        action = proposal['action']
        if action['type'] == 'finish':
            ctx.finish()
            return
        observation = ctx.act(action)
'''


class FixtureTransport:
    def __call__(self, request):
        role = request.get('role', '').lower()
        schema = request.get('response_schema') or {}
        if 'code' in schema or 'code' in schema.get('properties', {}) or any(s in role for s in ('meta', 'reflect', 'debug')):
            result = {'thought': 'Synthetic fixture: iterative single-action feedback loop.',
                      'name': 'Offline feedback-loop fixture', 'code': FIXTURE_CODE}
        else:
            messages = request.get('messages', [])
            # Only parse public input sent by the candidate. Scoring state is never supplied.
            task, observation = self._find_context(messages)
            instruction = task.get('instruction', '')
            history = observation.get('history', [])
            if history:
                action = {'type': 'finish'}
            else:
                text = re.search(r'Type (.+?),? then finish\.', instruction, re.I)
                click = re.search(r'Click\s*\((\d+),\s*(\d+)\)', instruction, re.I)
                if text:
                    action = {'type': 'type', 'text': text.group(1).rstrip(',')}
                elif click:
                    action = {'type': 'click', 'x': int(click.group(1)), 'y': int(click.group(2))}
                else:
                    action = {'type': 'finish'}
            result = {'action': action, 'thinking': 'Synthetic fixture proposal.', 'feedback': 'Proceed.',
                      'correct': True, 'principles': 'Use one action then read feedback.', 'choice': 'GUI Navigator'}
        return {'content': result, 'usage': {'input_tokens': 10, 'output_tokens': 20, 'cached_tokens': 0},
                'cost_usd': 0.0, 'synthetic': True}

    @classmethod
    def _find_context(cls, value):
        task, observation = {}, {}
        def visit(node):
            nonlocal task, observation
            if isinstance(node, dict):
                if 'instruction' in node:
                    task = node
                if 'history' in node and ('screenshot' in node or 'width' in node):
                    observation = node
                for item in node.values():
                    visit(item)
            elif isinstance(node, list):
                for item in node:
                    visit(item)
            elif isinstance(node, str):
                try:
                    decoded = json.loads(node)
                except (ValueError, TypeError):
                    # Seed message builders can put a public instruction before JSON context.
                    if 'Type ' in node and 'then finish.' in node:
                        match = re.search(r'Type [^\n]+?then finish\.', node)
                        if match:
                            task = {'instruction': match.group(0)}
                    if 'Click ' in node and 'then finish.' in node:
                        match = re.search(r'Click [^\n]+?then finish\.', node)
                        if match:
                            task = {'instruction': match.group(0)}
                    history = re.search(r'\nHistory: (.*?)\nFeedback:', node, re.S)
                    if history:
                        try:
                            parsed = ast.literal_eval(history.group(1))
                            if isinstance(parsed, list):
                                observation = {'history': parsed}
                        except (ValueError, SyntaxError):
                            pass
                    return
                if isinstance(decoded, (dict, list)):
                    visit(decoded)
        visit(value)
        return task, observation
