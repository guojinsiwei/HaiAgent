"""OpenCUA single-agent semantic exploration, one model request per turn."""
import base64
import copy
import hashlib
import io
import json
import logging
from pathlib import Path
from PIL import Image
from .upstream import load_official
from .compat import adapt_response, install_absolute_projector
from .actions import validate_actions
from .semantic import Exploration, split_response, require
from .policy import POLICY
from .boundary import validate_boundary
from .turn import validate_turn, TURN_POLICY

Official = load_official()
install_absolute_projector(Official)
VERSION = 'single-semantic-0.1.7'


class AbortTurn(BaseException):
    """Engineering interruption: escape upstream retries, never return model FAIL."""


class SingleAgent(Official.OpenCUAAgent):
    def __init__(self, config, run_dir, client=None, node=None):
        self.config = copy.deepcopy(config)
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        marker = self.run_dir/'single-agent.json'
        with marker.open('x', encoding='utf-8') as f:
            json.dump({'version': VERSION, 'architecture': 'one agent, one completion per observation',
                       'official_score': None, 'cross_task_memory': False}, f)
        self.client = client
        if client is None:
            # Reuse established metering, credential handling and API admission.
            from .runtime import MeteredClient
            self.client = MeteredClient(self.config, self.run_dir)
        super().__init__(model=config['solver_model'], history_type=config.get('history_type', 'action_history'),
            max_steps=config.get('max_steps', 100), max_image_history_length=config.get('max_image_history_length', 3),
            platform=config.get('platform', 'ubuntu'), max_tokens=config.get('initial_output_tokens', config['max_output_tokens']),
            temperature=0, coordinate_type='absolute', cot_level='l2')
        # Disambiguate the upstream multi-step formatting instruction without
        # changing the pinned source, action parser or model settings.
        self.system_prompt = self.system_prompt.replace(
            'For each step, provide your response in this format:',
            'For the CURRENT step only, provide one response in this format:')
        self.system_prompt += POLICY + TURN_POLICY
        super().reset(logging.getLogger('yz.single'))
        self.exploration = Exploration()
        self.frames = {}
        self.evidence = {}
        self.pending = None
        self.feedback = None
        self.instruction = None
        self.rounds = 0
        self._sent = False
        self._halted = False

    def reset(self, _logger=None):
        raise ValueError('construct a new SingleAgent with a fresh run directory for each task')

    def record_feedback(self, status='unknown', public_message=''):
        require(self.pending is not None, 'no dispatched action for receipt')
        require(status in ('success', 'failure', 'unknown'), 'invalid public receipt')
        require(self.feedback is None, 'receipt already supplied')
        self.feedback = {'status': status, 'public_message': str(public_message)[:2000]}

    def _log(self, name, value):
        with (self.run_dir/name).open('a', encoding='utf-8') as f:
            f.write(json.dumps(value, ensure_ascii=False)+'\n')

    def call_llm(self, payload, model):
        if self._sent:
            raise AbortTurn('one request already made; native automatic retry blocked')
        self._sent = True
        request = copy.deepcopy(payload)
        request['messages'][0]['content'] = request['messages'][0]['content'].replace('CURRENT_FRAME', self._frame)
        # Keep upstream prompts/history/screenshots and explicitly label raw frames.
        supplied = set()
        image_count = sum(part.get('type') == 'image_url'
            for msg in request['messages'] if isinstance(msg.get('content'), list)
            for part in msg['content'])
        frame_order = iter(list(self.frames)[-image_count:])
        for message in request['messages']:
            if not isinstance(message.get('content'), list):
                continue
            content = []
            for part in message['content']:
                if part.get('type') == 'image_url':
                    data = base64.b64decode(part['image_url']['url'].split(',', 1)[1])
                    sha = hashlib.sha256(data).hexdigest()
                    frame = next(frame_order)
                    require(self.frames[frame]['sha256'] == sha, 'upstream screenshot chronology differs')
                    supplied.add(frame)
                    content.append({'type': 'text', 'text': 'Raw screenshot '+frame})
                content.append(part)
            message['content'] = content
        self._supplied_evidence = {k: v for k, v in self.evidence.items()
                                   if set(v['frame_ids']) <= supplied}
        context = self.exploration.context(self._supplied_evidence, self._frame)
        context.update(original_task=self.instruction, round=self.rounds,
                       frame_ids=sorted(supplied), method_version=VERSION)
        request['messages'][-1]['content'].append({'type': 'text',
            'text': 'Task-local semantic exploration context:\n'+json.dumps(context, ensure_ascii=False)+
                '\nRESPONSE CONTRACT FOR THIS TURN (including turns with archived action history): '
                'Start with ## Semantic and the COMPLETE semantic JSON object required by the system, '
                'then native OpenCUA Observation/Thought/Action and one python GUI block. '
                'Do not omit Semantic or copy the old history format as your whole response. '
                'Use only listed F screenshot IDs for visible route conditions and E transition IDs '
                'for action effects/experiences. For the initial frame feedback outcome is unknown; '
                'experiences=[]. Never type shell commands even when a terminal is visible: use '
                'browser download and application GUI menus. Never use wget/curl/Script-Fu/devtools. '
                'Do not output tentative FINAL_ANSWER markers before actual termination. '
                'memory_checks entries contain id and conditions, not an independent applicable/reason. '
                'Copy every original when condition verbatim in order; judge each met/not_met/unknown '
                'against the CURRENT frame. All conditions are jointly required. '+TURN_POLICY})
        if self.config.get('solver_reasoning_effort'):
            request['reasoning_effort'] = self.config['solver_reasoning_effort']
        self._log('model-requests.jsonl', {'role': 'single_agent', 'payload': request})
        try:
            output = self.client.complete('single_agent', request)
            self._log('model-output.jsonl', {'round': self.rounds, 'output': output})
            value, native = split_response(output)
            validate_turn(native)
            draft = self.exploration.update(value, self._supplied_evidence, self._frame, supplied)
            native = adapt_response(native, self.screen_size)
            low, actions, _ = Official.parse_response_to_cot_and_action(native, self.screen_size, 'absolute')
            require('<Error>' not in low and bool(actions), 'invalid native OpenCUA action')
            validate_actions(actions)
            validate_boundary({'routes': list(draft.routes.values())}, actions)
            wanted = {'success': ['DONE'], 'failure': ['FAIL']}.get(value['completion']['status'])
            require(actions == wanted if wanted else actions not in (['DONE'], ['FAIL']), 'completion/action disagreement')
            normalized = copy.deepcopy(value)
            normalized['selection'] = copy.deepcopy(draft.selection)
            self._draft, self._semantic, self._raw = draft, normalized, output
            return native
        except Exception as exc:
            self._log('engineering-errors.jsonl', {'round': self.rounds, 'error': type(exc).__name__+': '+str(exc)})
            raise AbortTurn(str(exc)) from exc

    def predict(self, instruction, obs, **kwargs):
        if self._halted:
            raise AbortTurn('construct a fresh task instance after interruption/termination')
        if self.instruction is not None and instruction != self.instruction:
            raise AbortTurn('cross-task reuse forbidden')
        if self.rounds >= self.max_steps:
            raise AbortTurn('observation/action round limit reached')
        self.instruction = instruction
        data = obs['screenshot']
        with Image.open(io.BytesIO(data)) as image:
            self.screen_size = image.size
        self._frame = 'F'+str(self.rounds)
        (self.run_dir/'frames').mkdir(exist_ok=True)
        (self.run_dir/'frames'/f'{self._frame}.png').write_bytes(data)
        self.frames[self._frame] = {'sha256': hashlib.sha256(data).hexdigest()}
        if self.pending:
            eid = 'E'+str(self.rounds)
            self.evidence[eid] = {**self.pending, 'frame_ids': [self.pending['before_frame'], self._frame],
                'receipt': self.feedback or {'status': 'unknown', 'public_message': ''}}
        self.pending = None
        self.feedback = None
        self.rounds += 1
        self._sent = False
        old = (len(self.observations), len(self.actions), len(self.cots))
        try:
            _, actions, info = super().predict(instruction, obs, **kwargs)
            validate_actions(actions)
            self.exploration = self._draft
            self._log('semantic-history.jsonl', {'round': self.rounds, 'frame_id': self._frame,
                'update': self._semantic, 'official_score': None})
            if actions in (['DONE'], ['FAIL']):
                self._halted = True
            else:
                self.pending = {'before_frame': self._frame, 'actions': actions,
                                'route_id': self.exploration.selection['route_id'], 'dispatched': True}
            info.update(method_version=VERSION, model_calls=1, semantic=self._semantic, official_score=None)
            return self._raw, actions, info
        except BaseException:
            del self.observations[old[0]:]; del self.actions[old[1]:]; del self.cots[old[2]:]
            self._halted = True
            raise
