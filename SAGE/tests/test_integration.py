"""Regressions at the boundaries between method, experiment and official environment."""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest

from sage3 import Graph, Reply, Settings, Trace, run
from sage3.actions import parse
from sage3.accounting import snapshot
from sage3.experiment import run_batch, run_case
from sage3.maintenance import RepairPolicy
from sage3.osworld import OSWorldEnvironment, run_osworld
from sage3.surf import SurfEnvironment
from test_sage3 import Desktop, Model, native_desktop, png, CLICK, DONE
from test_sage3_maintenance import RepairModel


class BoundaryTests(unittest.TestCase):
    def test_wait_rpc_error_is_not_accepted(self):
        desktop = native_desktop(png("white"))
        def failed_wait(command, **kwargs):
            desktop.controller.execute_python_command("pyautogui.sleep(1)")
            return {"screenshot":png("white")},0,False,{}
        desktop.step.side_effect = failed_wait
        desktop.controller.execute_python_command.return_value = {"status":"error","returncode":1}
        with self.assertRaises(RuntimeError):
            OSWorldEnvironment(desktop,{"screenshot":png("white")}).step("WAIT",pause=0.5)
        self.assertEqual(desktop.controller.retry_times,3)

    def test_direct_case_is_collectable_without_runner_elapsed_marker(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grade = run_osworld(native_desktop(png("green")),{"id":"a","instruction":"green"},
                                Model(),trace=Trace(root/"measured/a"))
            report = snapshot(root)
            self.assertEqual(report["completed"],1)
            self.assertEqual(report["cases"][0]["task_sha256"],grade["task_sha256"])
            self.assertTrue(grade["task_sha256"])

    def test_surf_bridge_uses_native_wait_and_closes_owned_resources(self):
        from unittest.mock import Mock
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)/"case"
            trace = Trace(directory)
            process,lease = Mock(),Mock()
            process.poll.return_value = 0
            operations = []
            class Bridge:
                def __init__(self,out,proc):
                    self.out,self.seq = out,0
                def wait(self,name,seconds):
                    return {"task":"a","goal":"green","task_sha256":"pin"}
                def observe(self):
                    return png("green")
                def rpc(self,op,**kwargs):
                    self.seq += 1
                    operations.append((op,kwargs))
                    if op=="native_gui":
                        (self.out/f"native-{self.seq:03}.png").write_bytes(png("green"))
                        return {}
                    (self.out/"vm-cleanup.json").write_text(json.dumps({"owned_qemu_exited":True,"node_local_overlay_removed":True}))
                    return {"score":1.0}
            module = SimpleNamespace(launch=lambda out,tid:(process,lease),Bridge=Bridge)
            model = Model(['{"kind":"wait","args":{"seconds":20}}',DONE])
            grade = run_case({"id":"a","instruction":"green","sha256":"pin"},
                             lambda task:SurfEnvironment(module,directory),lambda task:model,trace=trace)
            self.assertEqual((grade["score"],grade["cleaned"]),(1,True))
            self.assertEqual(operations[0],("native_gui",{"literal":"pyautogui.sleep(20.0)"}))
            self.assertEqual(sum(op=="grade" for op,_ in operations),1)
            lease.close.assert_called_once()

    def test_unsuccessful_acknowledgement_is_not_replayed_or_counted(self):
        desktop = native_desktop(png("white"))
        calls = []
        def failed(command):
            calls.append((command,desktop.controller.retry_times))
            return {"status":"error","returncode":1}
        desktop.controller.execute_python_command.side_effect = failed
        original = desktop.controller.execute_python_command
        with TemporaryDirectory() as tmp:
            trace = Trace(Path(tmp)/"run")
            result = run("green",OSWorldEnvironment(desktop,{"screenshot":png("white")},trace),Model(),trace=trace)
            self.assertEqual((result.status,result.actions),("execution_error",0))
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0][1],1)
            self.assertEqual(desktop.controller.retry_times,3)
            self.assertIs(desktop.controller.execute_python_command,original)

    def test_modifier_is_released_when_click_fails(self):
        desktop = native_desktop(png("white"))
        commands = []
        def ack(command):
            commands.append(command)
            return {"status":"error" if "click(" in command else "success","returncode":1 if "click(" in command else 0}
        desktop.controller.execute_python_command.side_effect = ack
        env = OSWorldEnvironment(desktop,{"screenshot":png("white")})
        with self.assertRaises(RuntimeError):
            env.execute(parse('{"kind":"click","args":{"x":10,"y":20},"modifiers":["ctrl"]}',png("white")))
        self.assertEqual(commands,["pyautogui.keyDown('ctrl')","pyautogui.click(10,20)","pyautogui.keyUp('ctrl')"])

    def test_setup_failure_always_has_grade_and_result(self):
        desktop = native_desktop(png("white"))
        desktop.reset.side_effect = RuntimeError("bad snapshot")
        with TemporaryDirectory() as tmp:
            trace = Trace(Path(tmp)/"run")
            grade = run_osworld(desktop,{"id":"a","instruction":"green"},Model(),trace=trace)
            self.assertEqual(grade["status"],"setup_error")
            self.assertIsNone(grade["score"])
            self.assertEqual(json.loads((trace.directory/"result.json").read_text())["status"],"setup_error")
            self.assertTrue((trace.directory/"grade.json").exists())

    def test_done_requires_official_acknowledgement(self):
        desktop = native_desktop(png("green"))
        step = desktop.step.side_effect
        def no_done(command,**kwargs):
            obs,reward,done,info = step(command,**kwargs)
            return obs,reward,False,info
        desktop.step.side_effect = no_done
        with TemporaryDirectory() as tmp:
            grade = run_osworld(desktop,{"id":"a","instruction":"green"},Model(),trace=Trace(Path(tmp)/"run"))
            self.assertEqual(grade["status"],"evaluation_error")
            self.assertIsNone(grade["score"])
            desktop.evaluate.assert_not_called()

    def test_planner_runs_again_after_new_monitor_request(self):
        model = Model()
        original = model.complete
        planner_states = []
        def complete(role,state,images):
            if role == "planner":
                planner_states.append(dict(state))
            if role == "monitor":
                return Reply('{"progress":false,"replan":true,"evidence":"new obstacle"}',100,20)
            return original(role,state,images)
        model.complete = complete
        result = run("green",Desktop(),model,graph=replace(Graph(),advance=("planner","monitor","solver")))
        self.assertEqual(result.status,"verified")
        self.assertEqual(result.role_calls["planner"],3)
        self.assertEqual(planner_states[-1]["monitor"]["evidence"],"new obstacle")

    def test_python_action_fence_can_use_same_api_recovery(self):
        model = RepairModel(["```python\npyautogui.click(100,100)",DONE],[CLICK])
        with TemporaryDirectory() as tmp:
            result = run("green",Desktop(),model,trace=Trace(Path(tmp)/"run"),repair=RepairPolicy())
            self.assertEqual((result.status,result.repair_calls),("verified",1))

    def test_batch_isolates_setup_failure_and_collects_project_accounting(self):
        def make_desktop(task):
            desktop = native_desktop(png("green"))
            desktop.evaluate.return_value = 1.0
            if task["id"] == "bad":
                desktop.reset.side_effect = RuntimeError("initialization error")
            return desktop
        def make_model(task):
            return RepairModel(["```json\n"+CLICK,DONE],[CLICK])
        tasks = [{"id":"bad","instruction":"green"},{"id":"good","instruction":"green"}]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"batch"
            report = run_batch(tasks,make_desktop,make_model,out=root,jobs=2,
                               repair=RepairPolicy(),settings=Settings(max_calls=6))
            self.assertEqual((report["completed"],report["scored"],report["full_successes"]),(2,1,1))
            self.assertEqual(report["full_success_rate"],0.5)
            self.assertEqual(report["totals"]["project"]["calls"],6)
            self.assertEqual(report["totals"]["assistance"]["calls"],1)
            self.assertEqual(report["totals"]["total"]["calls"],7)
            self.assertTrue((root/"repair-cases.jsonl").exists())
            self.assertTrue((root/"results.csv").exists())
            with self.assertRaises(FileExistsError):
                run_batch(tasks,make_desktop,make_model,out=root)

    def test_model_is_closed_if_desktop_factory_fails(self):
        model = native_desktop(png("white"))
        def failed(task):
            raise RuntimeError("VM creation failed")
        with TemporaryDirectory() as tmp:
            grade = run_case({"id":"a","instruction":"green"},failed,lambda task:model,trace=Trace(Path(tmp)/"case"))
            self.assertEqual(grade["status"],"setup_error")
            model.close.assert_called_once()

    def test_unicode_uses_clipboard_transport(self):
        desktop = native_desktop(png("white"))
        env = OSWorldEnvironment(desktop,{"screenshot":png("white")})
        env.execute(parse('{"kind":"type","args":{"text":"中文"}}',png("white")))
        self.assertIn("_sage_text = '中文'",desktop.step.call_args.args[0])
        self.assertIn("clipboard_append",desktop.step.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
