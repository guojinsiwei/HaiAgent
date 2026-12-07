"""ASM memory reproduction around the common OpenCUA executor.

Memory update is an auxiliary call; it observes executed actions only and never
generates a competing GUI action. All calls use the same complete cost ledger.
"""
import json
from .asm_reproduction import ASMReproduction, RETRIEVAL_PROMPT, MEMORY_PROMPT, object_keys, text, SchemaError

MEMORY_ONLY = '''Maintain ASM task-local memory from the current observation and
the observed result of the previously executed action. Return JSON with only
{"memory":{"anchors":[],"invalidate":[]}}. Do not produce a GUI action.
Do not treat an intended effect as an observed fact.''' + MEMORY_PROMPT.replace(
    '{"action": {"action":"tap", "x":0, "y":0, "value":"", "x_end":0,\n "y_end":0,"direction":"","distance":""},\n "memory":', '{"memory":')

class ASMOpenCUA(ASMReproduction):
    def step_common(self, instruction, obs, step, execute, feedback=None):
        if self.instruction is not None and self.instruction != instruction:
            raise ValueError('ASM memory cannot cross tasks')
        self.instruction = instruction
        self.bank.observe(step,obs['screenshot'])
        selection = dict(subgoal=instruction,anchor_ids=[],reason='Empty bank')
        anchors=[]
        if self.bank.index():
            def validate(data):
                object_keys(data,('subgoal','anchor_ids','reason'))
                text(data['subgoal'],'subgoal');text(data['reason'],'reason')
                return data,self.bank.retrieve(data['anchor_ids'])
            _,(selection,anchors)=self._json_call('asm/retrieve',[
                dict(role='system',content=RETRIEVAL_PROMPT),
                dict(role='user',content=[dict(type='text',text=json.dumps(dict(
                    instruction=instruction,step=step,anchor_index=self.bank.index()),ensure_ascii=False)),
                    self.image(obs['screenshot'])])],validate)
        visible={step}
        for anchor in anchors:visible.update(e['step'] for e in anchor['evidence'])
        context=dict(instruction=instruction,current_step=step,subgoal=selection['subgoal'],anchors=anchors)
        content=[]
        if self.previous:
            visible.add(self.previous['step'])
            context['previous_action']=dict(step=self.previous['step'],actions=self.previous['actions'])
            if feedback:context['public_action_feedback']=feedback
            content += [dict(type='text',text='Previous screenshot'),self.image(self.previous['screenshot'])]
        content += [dict(type='text',text=json.dumps(context,ensure_ascii=False)),
                    dict(type='text',text='Current screenshot'),self.image(obs['screenshot'])]
        def validate_update(data):
            object_keys(data,('memory',))
            return data,self.bank.updated(data['memory'],visible,step,{a['id'] for a in anchors})
        degraded = None
        try:
            _,(data,bank)=self._json_call('asm/memory-update',[
                dict(role='system',content=MEMORY_ONLY),dict(role='user',content=content)],validate_update)
        except SchemaError as error:
            # Reject the entire unverified patch, retain last valid memory, and
            # let the common Solver inspect the current screenshot. Budget and
            # transport RunStop inherit BaseException and must still propagate.
            degraded = dict(stage='memory-update',reason=str(error),step=step,
                invalid_patch_applied=False,existing_memory_preserved=True)
            with (self.directory/'asm-degraded.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(degraded,ensure_ascii=False)+'\n')
            data={'memory':None};bank=self.bank
        before=set(self.bank.anchors)
        self.bank=bank
        # Keep recalled active versions and add newly observed versions this step.
        available={row['id'] for row in bank.index()}
        ids=[a['id'] for a in anchors if a['id'] in available]
        ids += [key for key in bank.anchors if key not in before and key in available]
        # The retrieved dependency closure already contains every ancestor;
        # additions may only link into it. At most 50 recalled + 8 new anchors.
        guidance=[bank.anchors[key] for key in ids]
        snapshot=dict(step=step,selection=selection,retrieved_ids=[a['id'] for a in anchors],
                      supplied_ids=[a['id'] for a in guidance],anchors=list(bank.anchors.values()),
                      memory_update=data['memory'],degraded=degraded)
        (self.directory/f'asm-state-{step:03d}.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2),encoding='utf-8')
        raw,actions,info=execute(obs,dict(method='ASM reproduction',terminal_scope='task',
            subgoal=selection['subgoal'],anchors=guidance,memory_update_status='unavailable' if degraded else 'applied'))
        self.previous=dict(step=step,actions=actions,screenshot=obs['screenshot'])
        return raw,actions,{**info,'method_label':'ASM on OpenCUA',
                           'retrieved_ids':snapshot['retrieved_ids'],'active_anchors':len(bank.index()),'memory_degraded':bool(degraded)}
