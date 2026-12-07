"""Method controllers; compatible with the existing environment worker API.

Use one controller per process. Upstream sources are frozen in adapted/ and their
provider backends are replaced with the all-role metered transport.
"""
import base64
import io
import json
import shutil
import sys
from pathlib import Path
from PIL import Image
from . import transport
from .grounding import ACI
from .common_executor import CommonOpenCUA
from infra.runtime import MeteredClient
from infra.runtime import RunStop
from opencua_base.python.runtime import RunStop as ExecutorStop

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'adapted'))

class FullLedgerClient(MeteredClient):
    def _complete_once(self, role, payload):
        with (self.path.parent/'model-requests.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(dict(id=len(self.calls)+1,role=role,payload=payload),ensure_ascii=False)+'\n')
        return super()._complete_once(role,payload)

class MethodAgent:
    def __init__(self, config, run_dir, client=None, **kwargs):
        client = client or FullLedgerClient(config, run_dir)
        self.config, self.directory, self.client = config, Path(run_dir), client
        self.directory.mkdir(parents=True,exist_ok=True)
        if (self.directory/'method-start.json').exists():
            raise ValueError('Use a fresh directory for every attempt')
        self.arm = config['method']
        self.max_steps = config.get('max_steps',100)
        self.steps = 0
        self.stopped = None
        self.executor = CommonOpenCUA(config, self.directory, client)
        self.instruction = None
        transport.CURRENT = transport.Session(client, config, run_dir)
        self.session = transport.CURRENT
        self.aci = ACI()
        self.aci.common_execute = self._execute
        self.history, self.milestones = [], []
        self.episode = ''
        if self.arm == 'vlaa_gui':
            from vlaa_gui.agents.worker import Worker
            from vlaa_gui.agents.verifier_agent import VerifierAgent
            self.worker = Worker({}, self.aci, embedding_engine=None, platform='linux',
                enable_reflection=True, observation_type='screenshot', search_engine=None,
                memory_type='null', coding_agent_flag=False, action_tts_num=1,
                enable_gate=True, loop_detection=True, feasibility_check=True)
            self.verifier = VerifierAgent({}, platform='linux')
        elif self.arm == 'agent_s1_fixed':
            from gui_agents.s1.core.AgentS import GraphSearchAgent
            bank = Path(config['fixed_memory_path'])
            manifest = json.loads((bank/'provenance.json').read_text())
            if manifest.get('test_fixture_only') and not getattr(client,'testing',False):
                raise ValueError('Unit-test memory cannot be used for a paid run')
            if not manifest.get('ready_for_evaluation') and config.get('phase')!='preparation' and not getattr(client,'testing',False):
                raise ValueError('Independent preparation memory is not frozen for evaluation')
            if not manifest.get('independent_preparation') or not manifest.get('excluded_evaluation_tasks'):
                raise ValueError('Fixed memory provenance gate not satisfied')
            dest = self.directory/'memory'
            shutil.copytree(bank/'kb', dest)
            (self.directory/'memory-source.json').write_text(json.dumps(manifest,indent=2))
            self.worker = GraphSearchAgent({}, self.aci, platform='linux',
                observation_type='screenshot', search_engine='llm',
                memory_root_path=str(self.directory), memory_folder_name='memory')
        elif self.arm == 'asm':
            from asm_official.prompts import _ACTION_SPACE_COMPACT, _decision_principles
            from .asm_reproduction import ASMReproduction, MEMORY_PROMPT
            from .asm_opencua import ASMOpenCUA
            self.asm = ASMOpenCUA(self.session,self.directory,'')
        else:
            raise ValueError('Unrecognized method')
        (self.directory/'method-start.json').write_text(json.dumps(dict(method=self.arm,benchmark=config['benchmark'],
            model=config['solver_model'],max_steps=self.max_steps,
            execution_base='OpenCUA',method_label=self.arm+' on OpenCUA'),ensure_ascii=False,indent=2),encoding='utf-8')

    @property
    def system_prompt(self):
        return self.executor.system_prompt

    @system_prompt.setter
    def system_prompt(self, value):
        self.executor.system_prompt = value

    def _execute(self, obs, context):
        return self.executor.step(self.instruction, obs, context)

    def record_feedback(self, status='unknown', public_message=''):
        self.feedback = dict(status=status,message=public_message)

    def _asm(self, instruction, obs):
        feedback=getattr(self,'feedback',None)
        self.feedback=None
        return self.asm.step_common(instruction,obs,self.steps,self._execute,feedback)

    def _asm_action(self, action, obs):
        name = action['action']
        if name=='FINISH':return ['DONE']
        if name in ('wait','capture_screen','need_feedback'):return ['time.sleep(1)']
        with Image.open(io.BytesIO(obs['screenshot'])) as image:
            w,h = image.size
        def coord(key,dimension):
            value=action[key]
            if isinstance(value,bool) or not isinstance(value,(float,int)) or not 0<=value<=1000:
                raise ValueError('ASM coordinates must use the declared 0..1000 range')
            return min(dimension-1,round(value*dimension/1000))
        if name in ('tap','double_click','right_click'):
            return [f"pyautogui.click({coord('x',w)}, {coord('y',h)}, clicks={2 if name=='double_click' else 1}, button={'right' if name=='right_click' else 'left'!r})"]
        if name=='text':return [self.aci.type(action['value'])]
        if name=='home':return ["pyautogui.press('home')"]
        if name=='back':return ["pyautogui.press('esc')" if self.config['benchmark']=='androidworld' else "pyautogui.hotkey('alt','left')"]
        if name=='swipe':
            return [self.aci.scroll(action['direction'],{'short':2,'medium':4,'long':8}.get(action.get('distance'),4))]
        if name=='hotkey':return [self.aci.hotkey(json.loads(action['value']))]
        if name=='press_key':return [self.aci.press_key(action['value'])]
        if name=='swipe_two_points' and self.config['benchmark']!='androidworld':
            return [f"pyautogui.moveTo({coord('x',w)}, {coord('y',h)})\npyautogui.dragTo({coord('x_end',w)}, {coord('y_end',h)}, duration=1)"]
        raise ValueError('Action requires environment adapter support: '+name)

    def predict(self, instruction, obs, **kwargs):
        try:
            raw, actions, info = self._predict(instruction, obs, **kwargs)
        except (RunStop, ExecutorStop) as exc:
            self.stopped = str(exc)
            return str(exc), ['FAIL'], {'suz_status':str(exc),'engineering_stop':True}
        if actions == ['DONE']:
            self.stopped = 'solver_declared_done'
        elif actions == ['FAIL']:
            code=info.get('opencua_info',info).get('original_code','')
            self.stopped = 'solver_declared_fail' if 'computer.terminate' in code and 'fail' in code else 'executor_limit_or_protocol_stop'
        return raw, actions, {**info, 'suz_status':self.stopped}

    def _predict(self, instruction, obs, **kwargs):
        if self.instruction is not None and instruction != self.instruction:
            raise ValueError('One task per isolated method agent')
        self.instruction = instruction
        if self.steps>=self.max_steps:
            self.stopped='step_limit'
            return 'step limit',['FAIL'],{}
        self.steps+=1
        transport.CURRENT=self.session
        self.aci.assign_screenshot(obs)
        if self.arm=='asm':
            raw,actions,info=self._asm(instruction,obs)
        elif self.arm=='vlaa_gui':
            info,actions=self.worker.generate_next_action(obs,instruction)
            raw=info['executor_plan']
            if actions==['DONE']:
                verdict=self.verifier.verify_completion(instruction,obs,'\n'.join(self.history),raw)
                info['completion_verifier']=verdict
                if not verdict['complete']:
                    # Official entry restarts the executor on rejected DONE.
                    # Its Agent wrapper references uninitialized planner fields;
                    # apply the executor reset directly and preserve verifier feedback.
                    self.worker.reset()
                    self.aci.verification_feedback = verdict
                    self.worker.generator_agent.add_system_prompt(self.worker.generator_agent.system_prompt+
                        '\nCompletion verification rejected: '+json.dumps(verdict))
                    actions=['time.sleep(0.1)']
        else:
            info,actions=self.worker.predict(instruction,obs)
            raw=info.get('executor_plan','')
            self.episode=self.worker.update_episodic_memory(info,self.episode)
            if actions in (['DONE'],['FAIL']):
                self.worker.update_narrative_memory('\n'.join(self.history+[raw]))
        self.history.append(raw)
        with (self.directory/'method-events.jsonl').open('a',encoding='utf-8') as out:
            out.write(json.dumps(dict(step=self.steps,raw=raw,actions=actions,info=info),ensure_ascii=False,default=str)+'\n')
        (self.directory/f'screenshot-{self.steps:03d}.png').write_bytes(obs['screenshot'])
        return raw,actions,info

    def close(self):
        self.executor.close()
