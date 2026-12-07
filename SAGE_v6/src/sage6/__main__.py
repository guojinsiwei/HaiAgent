"""Inspect candidate artifacts; real environments use experiment.run_case."""
import argparse
import json
from pathlib import Path
from .workflow import Workflow, default_workflow


def main():
    parser=argparse.ArgumentParser(prog='sage-v6')
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--validate',type=Path)
    group.add_argument('--export-default',type=Path)
    args=parser.parse_args()
    if args.validate:
        policy=Workflow.load(args.validate)
        print(json.dumps(dict(valid=True,policy_id=policy.identity)))
    else:
        with args.export_default.open('x',encoding='utf-8') as stream:
            json.dump(default_workflow().to_dict(),stream,indent=2)


if __name__=='__main__':main()
