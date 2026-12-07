"""One case runner and collector shared by CLI and batch experiments."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from time import monotonic

from .accounting import snapshot
from .core import Settings
from .workflow import default_workflow
from .osworld import run_osworld
from .records import Trace, write_json


def run_case(task, create_desktop, create_model, *, trace, settings=None, graph=None,
             repair=None, split="test", case_version=None, seed=0):
    desktop = model = None
    start = monotonic()
    grade = dict(run_id=trace.run_id,task_id=task["id"],score=None,status="initializing",
                 task_sha256=sha256(json.dumps(task,sort_keys=True).encode()).hexdigest())
    write_json(trace.directory/"grade.json",grade)
    try:
        model = create_model(task)
        desktop = create_desktop(task)
        grade = run_osworld(desktop,task,model,trace=trace,settings=settings,graph=graph,
                            repair=repair,split=split,case_version=case_version,seed=seed)
    except Exception as exc:
        grade.update(status="setup_error",error=type(exc).__name__)
        trace.event("case_error",error=type(exc).__name__)
        if not (trace.directory/"result.json").exists():
            trace.finish(dict(method="SAGE_v6",run_id=trace.run_id,task_id=task["id"],status="setup_error",
                              score=None,calls=0,actions=0,tokens=0,detail=type(exc).__name__))
    finally:
        errors = []
        for resource in (desktop,model):
            close = getattr(resource,"close",None)
            if close:
                try:
                    close()
                except Exception as exc:
                    errors.append(type(exc).__name__)
        grade.update(cleaned=not errors,cleanup_errors=errors,elapsed_seconds=round(monotonic()-start,3))
        if errors:
            grade["status"] = "cleanup_error"
        write_json(trace.directory/"grade.json",grade)
    return grade


def collect(root):
    root = Path(root)
    report = snapshot(root)
    scores = [row["score"] for row in report["cases"] if row["score"] is not None]
    report.update(scored=len(scores),full_successes=scores.count(1),partial=sum(0<s<1 for s in scores),
                  full_success_rate=scores.count(1)/report["completed"] if report["completed"] else None,
                  mean_score=sum(scores)/len(scores) if scores else None)
    write_json(root/"summary.json",report)
    fields = ["task","status","score","project_calls","project_tokens","assistance_calls",
              "assistance_tokens","total_calls","total_tokens"]
    with (root/"results.csv").open("w",newline="",encoding="utf-8") as stream:
        writer = csv.DictWriter(stream,fieldnames=fields)
        writer.writeheader()
        for case in report["cases"]:
            row = {key:case[key] for key in ("task","status","score")}
            for group in ("project","assistance","total"):
                row[group+"_calls"] = case["accounting"][group]["calls"]
                row[group+"_tokens"] = case["accounting"][group]["tokens"]
            writer.writerow(row)
    return report


def run_batch(tasks, create_desktop, create_model, *, out, settings=None, graph=None,
              repair=None, jobs=1, split="test", case_version=None, seed=0):
    tasks = list(tasks)
    if split not in {"train","validation","test"} or split != "test" and not case_version:
        raise ValueError("learning batches require a valid split and revision")
    if any(not isinstance(t,dict) or not isinstance(t.get("id"),str) or not isinstance(t.get("instruction"),str)
           or not t["instruction"].strip() for t in tasks):
        raise ValueError("tasks require explicit string identities and instructions")
    ids = [t["id"] for t in tasks]
    if not ids or len(set(ids))!=len(ids) or any(not isinstance(i,str) or not re.fullmatch(r"[\w.-]+",i)
                                              or i in {".",".."} for i in ids):
        raise ValueError("batch requires distinct filesystem-safe task IDs")
    if type(jobs) is not int or jobs<1:
        raise ValueError("jobs must be positive")
    settings,graph = settings or Settings(),graph or default_workflow()
    root = Path(out)
    root.mkdir(parents=True,exist_ok=False)
    (root/"measured").mkdir()
    write_json(root/"manifest.json",dict(settings=asdict(settings),graph=graph.to_dict(),jobs=jobs,split=split,
        case_version=case_version,seed=seed,repair=asdict(repair) if repair else None,
        tasks=[dict(id=t["id"],sha256=sha256(json.dumps(t,sort_keys=True).encode()).hexdigest()) for t in tasks]))
    def run_one(task):
        return run_case(task,create_desktop,create_model,trace=Trace(root/"measured"/task["id"]),settings=settings,
                        graph=graph,repair=repair,split=split,case_version=case_version,seed=seed)
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(run_one,tasks))
    from .maintenance import export
    export(root/"measured",root/"repair-cases.jsonl")
    return collect(root)
