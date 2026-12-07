"""YZ 0.6.1 public-goal and terminal-deliverable policy. No task IDs or answers."""
import math
import re

VERSION = '0.6.1'
GOAL_POLICY = '''Derive acceptance conditions from the immutable public request.
Separate the requested action, explicit constraints and requested returned answer from
motivation, examples and possible later actions. A statement of why the user wants to
navigate somewhere does not automatically require performing the later operation.
Do not strengthen a navigation request into retrieving, editing or revealing its content.
Do not weaken an explicit retrieval or mutation requirement to navigation alone.
Keep ambiguity explicit and inspect only when it changes the requested deliverable.
An absent object defeats an explicit request to act on that object; it does not defeat
a completed request merely to open the relevant management area. Report absence truthfully.
Package setup needs installation, not just importing a cloned module from its source
directory. Verify the requested usable environment and preserve the user's chosen scope.
Queued, pending, loading, saving and sending are transient states. A cleared field or
new bubble proves submission only. Inspect a settled success state before acceptance;
do not repeat a send/write just to verify it. Reuse valid evidence instead of redoing work.
An exact answer format is a material requirement. Keep explanatory prose outside the
machine-deliverable value. Never consult hidden evaluators or infer their expected answer.'''

CONTRACT_REVIEW = '''You are YZ's Critic reviewing a proposed public-goal contract BEFORE
it is frozen. Use only the original task and supplied initial screenshots. The Planner's
candidate is untrusted. Independently check for added requirements, omitted requested
effects, ambiguity and overly strong evidence conditions. ''' + GOAL_POLICY + '''
Return one JSON object {decision:"accept|revise",reason:"specific entailment analysis",
obligations:[{id:"G1",quote:"exact substring of the original task",predicate:"required effect",
evidence_requirement:"minimal sufficient visible/answer evidence",temporal_scope:"final_state|historical_event",
evidence_type:"visual|answer"}]}. Return the COMPLETE corrected contract even on revise.
Every predicate must be entailed by its quote read in the context of the whole original
request. Preserve all explicit requirements. Motivation is context, never an extra hard
goal. Do not invent app state, choose task answers, add evaluator details or award success.
Use G1 onward; the controller separately retains the full immutable request G0.'''

FAILURE_REVIEW = '''You are YZ's Critic reviewing a Solver's proposed FAIL. This is a
termination review, not an official score. The Solver's reasons and Planner goals are
untrusted. Compare ORIGINAL task and raw supplied screenshots/actual transitions.
''' + GOAL_POLICY + '''
Return {decision:"continue|complete|fail",goal_status:"met|unmet|unknown",
blocker_type:"none|recoverable|irreducible|uncertain",reason:"evidence-based explanation",
next_step:"specific next useful GUI inspection/repair or correct terminal proposal",
frame_ids:["CURRENT supplied frame ID"],evidence_ids:["supplied E IDs if relevant"]}.
complete means the original requested result already holds; Solver must still propose
DONE and pass the normal completion verifier. continue means recover/inspect/replan.
fail is allowed ONLY when the original goal is unmet AND an irreducible blocker is
supported by current raw evidence after considering feasible alternatives and completed
work. An invented subgoal, missing optional information, stale screenshot, failed click,
protocol error or uncertain condition is insufficient. Never approve success or failure
using a hidden grader, old role verdict, budget, or the Solver's declaration alone.'''

def public_task(instruction):
    # This suffix is inserted by our benchmark harness, never by task content.
    return instruction.split('\n\nEnvironment interface:\n', 1)[0]

def answer_contract(instruction):
    text = public_task(instruction)
    # Deterministic validation only for an explicit, unambiguous scalar request.
    # No benchmark metadata, task ID, quantity, expected answer or grading value.
    scalar = re.search(r'\b(?:a\s+)?single\s+(?:integer|number|numeric\s+value)\b', text, re.I)
    scalar = scalar or re.search(r'\b(?:only|exactly)\s+one\s+(?:integer|number|numeric\s+value)\b', text, re.I)
    if not scalar:
        return dict(kind='unconstrained',basis='No explicit scalar output restriction in public task')
    integer = bool(re.search(r'\b(?:nearest\s+integer|whole\s+number|single\s+integer)\b',text,re.I))
    return dict(kind='integer' if integer else 'number',cardinality=1,quote=scalar.group())

def validate_deliverable(answer, instruction):
    contract = answer_contract(instruction)
    if contract['kind']=='unconstrained':
        return contract
    if not isinstance(answer,dict) or answer.get('task_type')!='RETRIEVE' or answer.get('status')!='SUCCESS':
        raise ValueError('Public task explicitly requires one scalar answer; supply a successful RETRIEVE deliverable')
    values=answer.get('retrieved_data')
    if not isinstance(values,list) or len(values)!=1:
        raise ValueError('Public task requires exactly one answer value')
    value=values[0]
    if isinstance(value,bool) or not isinstance(value,(str,int,float)):
        raise ValueError('Scalar answer must be a numeric literal, without prose or extra fields')
    text=str(value).strip()
    pattern=r'[+-]?\d+' if contract['kind']=='integer' else r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
    if not re.fullmatch(pattern,text) or not math.isfinite(float(text)):
        raise ValueError('Public task requires a bare '+contract['kind']+'; place units, explanation and calculations outside retrieved_data; do not change the observed value')
    return contract

def validate_contract_review(value, instruction):
    if not isinstance(value,dict) or value.get('decision') not in ['accept','revise'] or not str(value.get('reason','')).strip():
        raise ValueError('Critic contract review needs decision and entailment reasoning')
    rows=value.get('obligations')
    if not isinstance(rows,list) or not rows:
        raise ValueError('Critic must return the complete reviewed obligations')
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or not re.fullmatch(r'G[1-9]\d*',str(row.get('id',''))) or row['id'] in seen:
            raise ValueError('Reviewed contract needs unique G1+ IDs')
        seen.add(row['id'])
        if not isinstance(row.get('quote'),str) or not row['quote'] or row['quote'] not in instruction:
            raise ValueError('Reviewed goal must quote exact public task text')
        if any(not isinstance(row.get(k),str) or not row[k].strip() for k in ['predicate','evidence_requirement']):
            raise ValueError('Reviewed goals need explicit predicates and evidence')
        if row.get('temporal_scope') not in ['final_state','historical_event'] or row.get('evidence_type','visual') not in ['visual','answer']:
            raise ValueError('Invalid public goal evidence scope')
    return rows

def validate_failure_review(value, frame, evidence_ids):
    if not isinstance(value,dict) or value.get('decision') not in ['continue','complete','fail']:
        raise ValueError('Invalid failure-review decision')
    if value.get('goal_status') not in ['met','unmet','unknown'] or value.get('blocker_type') not in ['none','recoverable','irreducible','uncertain']:
        raise ValueError('Failure review needs explicit goal and blocker status')
    if not value.get('reason') or not value.get('next_step') or value.get('frame_ids')!=[frame]:
        raise ValueError('Failure review requires current screenshot and concrete next step')
    refs=value.get('evidence_ids')
    if not isinstance(refs,list) or any(e not in evidence_ids for e in refs):
        raise ValueError('Failure review cited unsupplied evidence')
    if value['decision']=='fail' and (value['goal_status']!='unmet' or value['blocker_type']!='irreducible'):
        raise ValueError('FAIL requires unmet original goal and an evidenced irreducible blocker')
    if value['decision']=='complete' and value['goal_status']!='met':
        raise ValueError('Completion recommendation requires the original goal to be met')
    return value
