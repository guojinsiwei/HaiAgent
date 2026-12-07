"""Independent adapter to the official DesktopEnv pyautogui action interface."""
from dataclasses import asdict
from contextlib import ExitStack
import math
from numbers import Real
import json
from hashlib import sha256

from .actions import validate
from .runtime import run
from .records import write_json


def paste_command(text):
    """Use the guest's installed Tk/X11 clipboard, without xclip/xsel packages.

    Shift+Insert works in terminal and text widgets. Own both X11 selections
    while serving paste requests. A final newline is an explicit Enter key,
    preserving pyautogui.write('command\\n') semantics in address bars/terminals.
    """
    submit = text.endswith("\n")
    payload = text[:-1] if submit else text
    if submit and payload.endswith("\r"):
        payload = payload[:-1]
    if not payload:
        return "pyautogui.press('enter')" if submit else "pass"
    command = f"""import tkinter, time
_sage_text = {payload!r}
_sage_clip = tkinter.Tk()
_sage_clip.withdraw()
try:
    _sage_clip.clipboard_clear()
    _sage_clip.clipboard_append(_sage_text)
    _sage_owner = tkinter.Text(_sage_clip, exportselection=True)
    _sage_owner.insert('1.0', _sage_text)
    _sage_owner.tag_add('sel', '1.0', 'end-1c')
    _sage_owner.selection_own(selection='PRIMARY')
    _sage_clip.update()
    pyautogui.hotkey('shift','insert')
    _sage_until = time.monotonic()+0.5
    while time.monotonic() < _sage_until:
        _sage_clip.update()
        time.sleep(0.01)
finally:
    _sage_clip.destroy()
"""
    if submit:
        command += "pyautogui.press('enter')\n"
    return command


class OSWorldEnvironment:
    def __init__(self, desktop, observation, trace=None):
        if desktop.action_space != "pyautogui":
            raise ValueError("DesktopEnv requires action_space='pyautogui'")
        self.desktop = desktop
        self.png = observation["screenshot"]
        self.delivered = False
        self.trace = trace

    def observe(self):
        if self.delivered:
            self.png = self.desktop.controller.get_screenshot()
        self.delivered = True
        return self.png

    def step(self, command, *, pause=None):
        """Require positive GUI acknowledgements and disable ambiguous RPC retries."""
        controller = self.desktop.controller
        receipts = []
        special = command in ("WAIT", "DONE", "FAIL")
        original = controller.execute_python_command

        def receive(code, *args, **kwargs):
            retries = getattr(controller, "retry_times", None)
            if retries is not None:
                controller.retry_times = 1
            try:
                value = original(code, *args, **kwargs)
            except Exception:
                receipts.append(None)
                if self.trace:
                    self.trace.event("gui_receipt", command=code, receipt=None)
                raise
            finally:
                if retries is not None:
                    controller.retry_times = retries
            receipts.append(value)
            if self.trace:
                self.trace.event("gui_receipt", command=code, receipt=value)
            return value

        controller.execute_python_command = receive
        try:
            result = self.desktop.step(command, **({"pause":pause} if pause is not None else {}))
        finally:
            controller.execute_python_command = original
        if (not special and not receipts) or any(not isinstance(r,dict) or r.get("status") != "success" or
                                                r.get("returncode") != 0 for r in receipts):
            raise RuntimeError("GUI command acknowledgement missing or unsuccessful")
        self.png, self.delivered = result[0]["screenshot"], False
        return result

    def execute(self, action):
        action = validate(asdict(action), self.png)
        p = action.args
        functions = {"click": "click", "double_click": "doubleClick", "triple_click": "tripleClick",
                     "right_click": "rightClick", "move": "moveTo"}
        if action.kind in functions:
            command = f"pyautogui.{functions[action.kind]}({p['x']},{p['y']})"
        elif action.kind == "drag":
            command = f"pyautogui.moveTo({p['x']},{p['y']}); pyautogui.dragTo({p['to_x']},{p['to_y']},duration=0.5)"
        elif action.kind == "drag_to":
            command = f"pyautogui.dragTo({p['x']},{p['y']},duration=0.5)"
        elif action.kind == "scroll":
            prefix = f"pyautogui.moveTo({p['x']},{p['y']}); " if "x" in p else ""
            def wheel(pixels):
                return (1 if pixels > 0 else -1) * max(1, round(abs(pixels) / 120)) if pixels else 0
            command = prefix + f"pyautogui.hscroll({wheel(p['dx'])}); pyautogui.scroll({-wheel(p['dy'])})"
        elif action.kind == "type":
            if p["text"].isascii() and not any(ch in p['text'] for ch in '\n\r\t'):
                command = f"pyautogui.write({p['text']!r},interval=0.01)"
            else:
                command = paste_command(p["text"])
        elif action.kind == "press":
            command = f"pyautogui.press({p['key'].lower()!r})"
        elif action.kind == "hotkey":
            command = "pyautogui.hotkey(" + ",".join(repr(k.lower()) for k in p["keys"]) + ")"
        elif action.kind == "wait":
            observation, _, _, _ = self.step("WAIT", pause=p["seconds"] / 2)
            self.png, self.delivered = observation["screenshot"], False
            return
        else:
            raise ValueError("terminal action cannot be dispatched as input")
        with ExitStack() as releases:
            for key in p.get("modifiers",[]):
                releases.callback(self.step, f"pyautogui.keyUp({key!r})")
                self.step(f"pyautogui.keyDown({key!r})")
            self.step(command)



def run_osworld(desktop, task, model, *, trace, settings=None, graph=None, split="test", case_version=None, seed=0, repair=None):
    task_sha256 = sha256(json.dumps(task,sort_keys=True).encode()).hexdigest()
    grade = {"run_id":trace.run_id, "task_id":task.get("id"), "task_sha256":task_sha256,
             "score":None, "status":"initializing"}
    write_json(trace.directory / "grade.json", grade)
    stage = "setup"
    try:
        if split not in {"train","validation","test"} or not task.get("id") or not task.get("instruction"):
            raise ValueError("invalid task or split")
        if split != "test" and not case_version:
            raise ValueError("learning requires an explicit environment/model revision")
        revision = json.dumps({"revision":case_version, "seed":seed,
            "task_sha256":task_sha256},sort_keys=True)
        observation = desktop.reset(task_config=task, seed=seed)
        env = OSWorldEnvironment(desktop, observation, trace=trace)
        stage = "solve"
        result = run(task["instruction"], env, model, settings=settings, graph=graph, trace=trace,
                     task_id=task["id"], split=split, case_version=revision, repair=repair)
        grade.update(episode_status=result.status, status=result.status, **result.accounting())
        if result.status not in {"model_error","execution_error"}:
            stage = "evaluation"
            if result.status in {"verified","infeasible"}:
                terminal = "FAIL" if result.status == "infeasible" else "DONE"
                _, _, done, _ = env.step(terminal)
                if not done:
                    raise RuntimeError("official environment did not acknowledge "+terminal)
            score = desktop.evaluate()
            if isinstance(score,bool) or not isinstance(score,Real) or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError("invalid official score")
            grade.update(status="graded",score=float(score))
    except Exception as exc:
        grade.update(status=stage+"_error",error=type(exc).__name__,detail=str(exc)[:240])
        trace.event("benchmark_error",stage=stage,error=type(exc).__name__)
        if not (trace.directory / "result.json").exists():
            trace.finish(dict(method="SAGE_v5",run_id=trace.run_id,task_id=task.get("id"),split=split,
                              status=grade["status"],score=None,calls=0,actions=0,tokens=0,detail=grade["detail"]))
    write_json(trace.directory / "grade.json",grade)
    return grade
