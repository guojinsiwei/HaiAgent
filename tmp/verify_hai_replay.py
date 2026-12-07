"""Replay observed HAI events through memory code without executing commands."""
import json, sys, shlex, hashlib
from pathlib import Path
from collections import Counter
root=Path('/var/tmp/lizh639-lhtb-hai082-only-r1')
sys.path.insert(0,str(root/'hai-project/src'))
from terminal_context.core import TaskContext, size
from terminal_context.types import TerminalEvent, Limits
from haiagent.semantic import action_profile
from haiagent.storage import digest
src=root/'hai-project/src'
source_hash=digest({str(p.relative_to(src)):hashlib.sha256(p.read_bytes()).hexdigest()
                   for package in ('haiagent','terminal_context') for p in sorted((src/package).rglob('*.py'))})
for row in json.loads((root/'summary.json').read_text()):
    if row['task'] not in ('foldseek-paper-reproduction','satellite-flood-change-detection-audit','unison-paper-reproduction'):
        continue
    agent=Path(row['report']).parent/'agent'
    ev=[json.loads(x) for x in (agent/'method/events.jsonl').read_text().splitlines()]
    au=[json.loads(x) for x in (agent/'audit.jsonl').read_text().splitlines()]
    panel=json.loads(next(e for e in au if e['event']=='model_request')['messages'][1]['content'])
    workspace=Path(panel['workspace'])
    context=TaskContext(row['task'],'Follow the protected task instruction and constraints in the enclosing request.',limits=Limits(feedback_chars=2200))
    results=[]; current=None;unsupported=0
    starts={e['call_id']:e for e in ev if e['event']=='tool_start'}
    match_checks=[]
    for e in ev:
        if e['event']!='tool_end': continue
        start=starts[e['call_id']];d=start['command'];r=e['result']
        if d['argv'][0] in ('cat','head','tail'):unsupported+=1
        profile=action_profile(d,workspace)
        before=start['before_revision'];after=e['after_revision']
        context.set_scope(cwd=str(workspace),workspace=before,environment=None,file_revisions={})
        context.observe(TerminalEvent(task_id=row['task'],command=shlex.join(d['argv']),
            stdout=r.get('stdout',''),stderr=r.get('stderr',''),exit_code=r.get('exit_code'),
            cwd=str((workspace/d.get('cwd','.')).resolve()),workspace=after,environment=None,
            timed_out=r.get('timed_out',False),blocked=r.get('blocked',False),output_truncated=r.get('output_truncated',False),
            input_digest=hashlib.sha256((d.get('stdin') or '').encode()).hexdigest(),workspace_before=before,
            strategy=d.get('strategy',''),subgoal=d.get('subgoal',''),direction_key=profile['direction_key'],
            direction_summary=profile['summary'],direction_targets=tuple(profile['targets'])))
        context.set_scope(cwd=str(workspace),workspace=after,environment=None,file_revisions={})
        mem=context.snapshot()['memories']
        if mem and not results:
            recalled=context.recall(context.current_query(ev[0]['instruction'][:500]),include_historical=True)
            view=context.build_prompt(max_units=12000,query=context.current_query(ev[0]['instruction'][:500]),include_feedback=False,include_progress=True)
            observed=next((m for m in ev if m['event']=='automatic_memory'),{})
            original_matches=context.match_action(profile['direction_key'],profile['targets'])
            original_scope=dict(context.scope)
            context.set_scope(cwd=mem[0]['scope']['cwd'],workspace=after,environment=None,file_revisions={})
            normalized_matches=context.match_action(profile['direction_key'],profile['targets'])
            normalized_view=context.build_prompt(max_units=12000,query=context.current_query(ev[0]['instruction'][:500]),include_feedback=False,include_progress=True)
            larger_view=context.build_prompt(max_units=18000,query=context.current_query(ev[0]['instruction'][:500]),include_feedback=False,include_progress=True)
            context.set_scope(**original_scope,file_revisions={})
            results.append({'call_id':e['call_id'],'memory_id':mem[0]['id'], 'serialized_memory_bytes':size([mem[0]]),
                'memory_budget_bytes':3000,'recall_ids':[m['id'] for m in recalled],
                'selected_ids':view.selected_memory_ids,'validity':mem[0]['validity'],
                'scope':context.scope, 'memory_scope':mem[0]['scope'], 'observed_validity':observed.get('validity'),
                'match_count_original_scope':len(original_matches), 'match_count_normalized_scope':len(normalized_matches),
                'selected_normalized_3000_bytes':normalized_view.selected_memory_ids,
                'selected_normalized_4500_bytes':larger_view.selected_memory_ids,
                'conclusion_matches_log':mem[0]['conclusion']==observed.get('conclusion'),
                'evidence_ids_match_log':[x['id'] for x in mem[0]['evidence']]==observed.get('evidence_ids')})
    print(json.dumps({'task':row['task'],'source_hash_matches':source_hash==ev[0]['protocol']['source_sha256'],
        'unsupported_file_tracker_commands':unsupported,'first_memory_replay':results}))
