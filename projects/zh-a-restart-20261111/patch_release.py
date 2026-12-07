from pathlib import Path

ROOT = Path(__file__).resolve().parent


def replace(path, old, new):
    file = ROOT / path
    source = file.read_text(encoding='utf-8')
    assert source.count(old) == 1, (path, old[:80], source.count(old))
    file.write_text(source.replace(old, new), encoding='utf-8')


replace('source/yz_source/python/protocol_normalization.py',
        "    if method in ('done','fail'):\n        final_answer",
        "    if method == 'fail':\n        raise ValueError('Voluntary abandonment is forbidden. Continue using the GUI or revise the plan.')\n"
        "    if method in ('done','wait','sleep'):\n"
        "        for name in ('code','codes'):\n"
        "            if name in fields and fields[name] in (None, '', []):\n"
        "                fields.pop(name)\n"
        "    if method in ('done','fail'):\n        final_answer")
replace('source/yz_source/python/protocol_normalization.py',
        "        if final_answer is not None and (method != 'done' or not isinstance(final_answer,str)",
        "        if isinstance(final_answer, dict):\n"
        "            final_answer = json.dumps(final_answer, ensure_ascii=False)\n"
        "        if final_answer is not None and (method != 'done' or not isinstance(final_answer,str)")
replace('source/additive/agent.py',
        "'Or type wait, done, fail without code. For done, include optional \"answer\":\"...\" '",
        "'Or type wait or done without code. Voluntary fail/abandonment is forbidden. "
        "Continue interacting or revise your plan when blocked. For done, include optional \"answer\":\"...\" '")
replace('source/additive/agent.py', "for attempt in range(2):", "for attempt in range(3):")
replace('source/additive/agent.py', "                    if attempt:\n", "                    if attempt == 2:\n")
replace('source/additive/agent.py',
        "            if action['type'] == 'gui':",
        "            if action['type'] == 'fail':\n"
        "                raise ValueError('Voluntary abandonment is forbidden')\n"
        "            if action['type'] == 'done' and getattr(self, 'answer_protocol', None) == 'webarena_verified':\n"
        "                from .web_answer import validate_answer\n"
        "                validate_answer(action.get('answer'))\n"
        "            if action['type'] == 'gui':")
replace('native_base.py',
        "   write(self.out/'protocol-failure.json',{'error':str(e),'normal_model_failure':True});self.stopped='solver_declared_fail';return '',['FAIL'],{'suz_status':self.stopped}",
        "   write(self.out/'protocol-failure.json',{'error':str(e),'category':'protocol_failure','submitted_fail':False})\n"
        "   self.stopped='protocol_failure'\n"
        "   raise RuntimeError('protocol_failure: '+str(e)) from e")
replace('native_base.py',
        "  if action['type'] in ['done','fail']:",
        "  if action['type']=='fail':raise RuntimeError('forbidden_voluntary_abandonment')\n"
        "  if action['type'] in ['done','fail']:")
replace('batch-r2.py',
        "   if bench=='webarena_verified':\n    original=self.service.complete",
        "   if bench=='webarena_verified':\n    self.native.answer_protocol=bench\n    original=self.service.complete")
replace('batch-r2.py',
        "For a Web done action, include answer as an object with task_type (RETRIEVE, MUTATE, NAVIGATE), status (SUCCESS, ACTION_NOT_ALLOWED_ERROR, PERMISSION_DENIED_ERROR, NOT_FOUND_ERROR, DATA_VALIDATION_ERROR, UNKNOWN_ERROR), retrieved_data (list or null), and error_details (null or string), based only on visible observations.",
        "For Web done, answer MUST be a JSON-encoded string containing an object with task_type (RETRIEVE, MUTATE, NAVIGATE), status SUCCESS, retrieved_data (list for RETRIEVE, null otherwise), and error_details null. Example answer string: {\"task_type\":\"RETRIEVE\",\"status\":\"SUCCESS\",\"retrieved_data\":[\"observed item\"],\"error_details\":null}. Use only visible observations. Plain prose and bare arrays are invalid. If unfinished, continue GUI actions. Voluntary abandonment is forbidden.")

# Queue only the runnable learning frontier and preserve task-order commits.
replace('batch-r2.py', "for pid,(p,t,case,key) in list(active.items()):",
        "for pid,(p,t,case,key) in list(active.items()):")
replace('batch-r2.py', "    if p.poll() is None:continue", "    if p.poll() is None:break")
replace('batch-r2.py', "   for t in list(pending):",
        "   frontier=[t for t in pending if not dependency(t)][:max(0,room)]\n"
        "   for t in frontier:")
replace('batch-r2.py', "key='zh-batch:'+bench+':'+phase+':'+t['task_id']",
        "key=ROOT.name+':'+bench+':'+phase+':'+t['task_id']")
replace('batch-r2.py',
        "  if task['task_id']=='69acbb55-d945-4927-a87b-8480e1a5bb7e':",
        "  if task['task_id'] in ('69acbb55-d945-4927-a87b-8480e1a5bb7e','873cafdd-a581-47f6-8b33-b9696ddb7b05'):")

for filename in ('batch-r2.py', 'native_base.py'):
    compile((ROOT / filename).read_text(encoding='utf-8'), filename, 'exec')
