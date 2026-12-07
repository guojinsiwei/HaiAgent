"""One pinned OpenCUA action generator for every migrated method.

No native Worker action generation, separate grounding request, or SUZ role is
called here. Method contexts are supplemental input to the shared executor.
"""
import io
import json
from PIL import Image
from opencua_base.python.suz_agent import SUZAgent, Official
from opencua_base.python.actions import validate_actions


class CommonOpenCUA(SUZAgent):
    def __init__(self, config, directory, client):
        super().__init__({**config, 'mode':'opencua_baseline', 'visual_overlay':False},
                         directory, client=client)
        self.bound_instruction = None

    def step(self, instruction, obs, context):
        if self.bound_instruction is not None and instruction != self.bound_instruction:
            raise ValueError('OpenCUA executor cannot cross tasks')
        self.bound_instruction = instruction
        self.current_screenshot = obs['screenshot']
        with Image.open(io.BytesIO(self.current_screenshot)) as image:
            self.screen_size = image.size
        self.guidance = dict(system=(
            'Method guidance follows. Use it for planning and memory only; keep the '
            'OpenCUA action syntax and GUI permissions. Historical model conclusions '
            'are fallible and do not establish task completion. '
            'When terminal_scope is subtask, success/fail refers to that subtask; '
            'the outer task planner decides whether the whole task is finished.'),
            payload=context, images=[])
        lengths = tuple(len(x) for x in (self.actions, self.observations, self.cots))
        raw, actions, info = Official.OpenCUAAgent.predict(self, instruction,
                                                          {'screenshot':obs['screenshot']})
        try:
            validate_actions(actions)
        except (ValueError, SyntaxError, TypeError):
            self._rollback_proposal(lengths)
            raise
        self._audit('common_opencua_step', dict(context=context, actions=actions,
                                               native_worker_generation=False,
                                               separate_grounding=False))
        return raw, actions, info

    def close(self):
        # No SUZ controller or child process is instantiated in this release.
        assert self.bridge is None


def upstream_step(worker, method, scope):
    """Called at the original Worker's action-generation boundary.

    All original planning, retrieval, gate creation and reflection above this
    boundary execute normally. Native action-generation code below is removed.
    """
    if worker.turn_count == 0:
        worker._common_memory = {
            key:scope[key] for key in ('retrieved_similar_subtask','retrieved_subtask_experience')
            if key in scope}
    context = dict(method=method, terminal_scope='subtask' if method=='agent_s' else 'task',
                   reflection=scope.get('reflection'),
                   memories=getattr(worker,'_common_memory',{}))
    if method == 'agent_s':
        context.update(subtask=scope['subtask'], subtask_info=scope['subtask_info'],
                       future_tasks=[dict(name=n.name,info=n.info) for n in scope['future_tasks']],
                       completed_tasks=[dict(name=n.name,info=n.info) for n in scope['done_task']])
    else:
        context['completion_criteria'] = worker.gate_criteria_str
        context['verification_feedback'] = getattr(worker.grounding_agent,'verification_feedback',None)
    raw, actions, original_info = worker.grounding_agent.common_execute(scope['obs'],context)
    code = '\n'.join(actions)
    info = dict(executor_plan=raw, plan_code=code, exec_code=code,
                reflection=scope.get('reflection'), common_executor='OpenCUA',
                opencua_info=original_info)
    if method == 'agent_s':
        info.update(current_subtask=scope['subtask'],current_subtask_info=scope['subtask_info'])
        worker.planner_history.append(raw)
        worker.tree_inputs.append(scope['tree_input'])
    else:
        worker.worker_history.append(raw)
    worker.generator_agent.add_message(raw, role='assistant')
    worker.screenshot_inputs.append(scope['obs']['screenshot'])
    worker.turn_count += 1
    if method=='vlaa':worker.flush_messages()
    return info, actions
