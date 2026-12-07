"""Run a single task or a batch through the common experiment runner."""
import argparse
import json
import os
from pathlib import Path

from . import Graph, OpenCUAClient, Settings, Trace
from .core import merge_config, unique_object
from .experiment import run_case, run_batch
from .maintenance import RepairPolicy


def main():
    parser = argparse.ArgumentParser(description="SAGE v10 five-role OSWorld agent")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--task",type=Path)
    inputs.add_argument("--manifest",type=Path,help="JSON array of official task JSON paths")
    backend = parser.add_mutually_exclusive_group(required=True)
    backend.add_argument("--path-to-vm")
    backend.add_argument("--bridge",type=Path,help="surf VM infrastructure module")
    parser.add_argument("--bridge-sha256",help="expected surf bridge source hash")
    parser.add_argument("--provider",default="docker")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--config",type=Path,help="shared settings, graph and repair JSON")
    parser.add_argument("--memory-mode", choices=["semantic", "v4"],
                        help="task-local semantic memory (default) or the v4 context for a paired control")
    parser.add_argument("--graph",type=Path)
    parser.add_argument("--case-version",required=True)
    parser.add_argument("--split",choices=["train","validation","test"],default="test")
    parser.add_argument("--repair-actions",action="store_true")
    parser.add_argument("--jobs",type=int,default=1)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object) if args.manifest else None
    config = {key:manifest[key] for key in ("settings","graph","repair") if key in manifest} if isinstance(manifest,dict) else {}
    try:
        override = json.loads(args.config.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object) if args.config else {}
        config = merge_config(config, override)
        settings_fields = dict(config.get("settings", {}))
        if args.memory_mode is not None:
            settings_fields["memory_mode"] = args.memory_mode
        settings = Settings(**settings_fields)
        graph = Graph.from_dict(config["graph"]) if "graph" in config else Graph()
        if args.graph:
            graph = Graph.load(args.graph)
        repair = RepairPolicy() if args.repair_actions else None
        if "repair" in config:
            repair = RepairPolicy(**config["repair"]) if config["repair"] is not None else None
    except (ValueError, TypeError) as exc:
        parser.error(str(exc))
    module = None
    if args.bridge:
        from .surf import load_bridge
        module,digest = load_bridge(args.bridge,args.bridge_sha256)
        args.case_version = json.dumps([args.case_version,digest])
    else:
        from desktop_env.desktop_env import DesktopEnv
    def create_desktop(task):
        if module is not None:
            from .surf import SurfEnvironment
            directory = args.out/"measured"/task["id"] if args.manifest else args.out
            return SurfEnvironment(module,directory)
        return DesktopEnv(provider_name=args.provider,path_to_vm=args.path_to_vm,action_space="pyautogui",
                          require_a11y_tree=False,require_terminal=False,headless=True)
    def create_model(task):
        return OpenCUAClient(base_url=os.environ["SAGE_BASE_URL"],api_key=os.environ["SAGE_API_KEY"],settings=settings)
    options = dict(settings=settings,graph=graph,repair=repair,split=args.split,case_version=args.case_version)
    if args.task:
        task = json.loads(args.task.read_text(encoding="utf-8-sig"))
        result = run_case(task,create_desktop,create_model,trace=Trace(args.out),**options)
    else:
        if isinstance(manifest,dict):
            tasks = manifest["tasks"]
        else:
            tasks = [json.loads((args.manifest.parent/path).read_text(encoding="utf-8-sig")) for path in manifest]
        result = run_batch(tasks,create_desktop,create_model,out=args.out,jobs=args.jobs,**options)
    print(json.dumps(result,ensure_ascii=False))


if __name__ == "__main__":
    main()
