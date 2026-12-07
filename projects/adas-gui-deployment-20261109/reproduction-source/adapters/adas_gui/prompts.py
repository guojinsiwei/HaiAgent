"""GUI-specific ADAS instructions; the archive is never filtered or truncated."""
import json


CANDIDATE_SCHEMA = {
    "type": "object", "required": ["thought", "name", "code"],
    "properties": {"thought": {"type": "string"}, "name": {"type": "string"},
                   "code": {"type": "string"}},
}

SYSTEM_PROMPT = """You design agent architectures for complete GUI episodes using ADAS.
Return a JSON object containing thought, name, and code. Code must define
def run(task, ctx). task is a public dict containing only instruction.
Use Python control flow, lists, dicts, functions and safe builtins, without imports,
files, network, subprocesses, private attributes, reflection, eval or exec.
The trusted evaluator and hidden task score are unavailable to candidate code.

Exact context API:
obs = ctx.observe() -> dict with screenshot (a real PNG data URL), history (public
action/feedback records), width, height, and feedback. To let a model see the image,
pass images=[obs['screenshot']] to ctx.llm; putting a path or placeholder in text
does not supply an image. Do not decode images in the candidate.
ctx.llm(role, messages, images=None, response_schema=None) -> JSON dict. messages
is a list of {'role': 'user', 'content': text} records. Request an action object
inside the result, e.g. {'thinking': 'brief rationale', 'action': {'type':'click',
'x':20,'y':30}}. Read result['action'], never send the whole response to act.
ctx.act(action) -> fresh observation with feedback and history. Supported actions:
click/double_click (x,y), drag (start=[x,y],end=[x,y]), scroll (dx,dy), type (text),
hotkey (keys list), wait, finish. Use screenshot pixel coordinates.
ctx.finish(answer=None) terminates the episode. If proposed action type is finish,
call ctx.finish(action.get('answer')) and return. Do not make further ctx calls.
Repeat screenshot -> model proposals -> choose ONE actual action -> fresh feedback.
Ensembles and debate compare proposals inside the model; they must not execute
alternative branches in the real environment. Trusted episode budgets and the watchdog
apply to every model request, observation and action. Do not catch budget stops.

Architecture search has full evaluated code and fitness in ARCHIVE_JSON. Propose
an interesting design using these results. Keep legitimate failures and zero scores
distinct from program bugs. Do not use mathematical integer-answer formatting.
Offline fixture scores are synthetic plumbing checks, never benchmark evidence.
"""


def get_prompt(archive):
    """Match the upstream full-archive proposal contract."""
    return SYSTEM_PROMPT, ("Design the next GUI controller. Provide thought, name, and complete code.\n"
                           "ARCHIVE_JSON\n" + json.dumps(archive, ensure_ascii=False))


def get_reflexion_prompt(previous=None):
    reference = ""
    if previous is not None:
        reference = "\nPrevious evaluated architecture:\n" + json.dumps(previous, ensure_ascii=False)
    return (
        "Reflection 1: Assess novelty, role topology, GUI feedback, image delivery and feasibility. "
        "Revise the architecture if useful. Return reflection, thought, name, and full code." + reference,
        "Reflection 2: Check every API call and control-flow branch. Preserve thought and name; "
        "return reflection, thought, name, and the final corrected full code. Exactly one action "
        "may be committed per step; use actual screenshot data in images.",
    )


def get_debug_prompt(error):
    return ("Localized program/interface error:\n" + str(error) +
            "\nDebug this implementation while preserving its architectural thought. "
            "Return thought, name, debug_thought and complete code. A legitimate zero score "
            "alone is not an error and must not cause retries.")
