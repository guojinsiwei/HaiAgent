"""Resource-managed adapter to the existing surf OSWorld VM infrastructure."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path


class SurfEnvironment:
    action_space = "pyautogui"

    def __init__(self, bridge_module, directory):
        self.module, self.directory = bridge_module, Path(directory)
        self.process = self.lease = self.bridge = None
        self.png = None
        self.score = None
        self.controller = self
        self.retry_times = 1

    def reset(self, task_config, seed=0):
        if self.process is not None:
            raise RuntimeError("a surf case can only be initialized once")
        if seed != 0:
            raise ValueError("the pinned surf bridge supports its native seed only")
        (self.directory/"vm").mkdir()
        (self.directory/"home").mkdir(mode=0o700)
        self.process,self.lease = self.module.launch(self.directory,task_config["id"])
        self.bridge = self.module.Bridge(self.directory/"vm",self.process)
        ready = self.bridge.wait("ready.json",950)
        if ready["task"] != task_config["id"] or ready["goal"].strip() != task_config["instruction"].strip():
            raise RuntimeError("native task identity or instruction differs from the manifest")
        if task_config.get("sha256") and ready["task_sha256"] != task_config["sha256"]:
            raise RuntimeError("native task source differs from the manifest")
        self.png = self.bridge.observe()
        return {"screenshot":self.png}

    def get_screenshot(self):
        self.png = self.bridge.observe()
        return self.png

    def execute_python_command(self, command):
        receipt = self.bridge.rpc("native_gui",literal=command)
        if "error" in receipt:
            return {"status":"error","returncode":1,"error":receipt["error"]}
        self.png = (self.directory/"vm"/f"native-{self.bridge.seq:03}.png").read_bytes()
        return {"status":"success","returncode":0}

    def step(self, command, pause=0):
        if command in {"DONE","FAIL"}:
            if command == "FAIL":
                receipt=self.controller.execute_python_command("FAIL")
                if not isinstance(receipt,dict) or receipt.get('status')!='success' or receipt.get('returncode')!=0:
                    raise RuntimeError('native FAIL was not acknowledged')
            self.evaluate()
            return {"screenshot":self.png},0,True,{}
        if command == "WAIT":
            command = f"pyautogui.sleep({pause*2!r})"
        receipt = self.controller.execute_python_command(command)
        return {"screenshot":self.png},0,False,{"receipt":receipt}

    def evaluate(self):
        if self.score is None:
            self.score = self.bridge.rpc("grade")["score"]
        return self.score

    def close(self):
        if self.process is None:
            return
        (self.directory/"vm/ABORT").touch()
        try:
            self.process.wait(timeout=350)
            receipt = json.loads((self.directory/"vm/vm-cleanup.json").read_text())
            if not all(receipt.get(k) is True for k in ("owned_qemu_exited","node_local_overlay_removed")):
                raise RuntimeError("native VM cleanup was not confirmed")
        finally:
            if self.lease is not None and self.process.poll() is not None:
                self.lease.close()


def load_bridge(path, expected=None):
    path = Path(path).resolve()
    digest = sha256(path.read_bytes()).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError("VM bridge source hash mismatch")
    spec = importlib.util.spec_from_file_location("sage_surf_bridge_"+digest,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module,digest
