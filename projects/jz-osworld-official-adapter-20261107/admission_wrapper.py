"""Dispatch the unchanged frozen launcher after external admission."""
import argparse
from pathlib import Path
import runpy
from episode_admission import enter

parser=argparse.ArgumentParser()
parser.add_argument('mode',choices=['manager','arm','episode'])
parser.add_argument('--root',type=Path,required=True)
parser.add_argument('--stage',type=Path,required=True)
parser.add_argument('--arm');parser.add_argument('--job',type=Path)
args=parser.parse_args()
if args.mode=='episode':enter(args.root.resolve(),args.arm)
module=runpy.run_path(str(Path(__file__).with_name('launch_twelve.frozen.py')))
# Existing coordinators keep their loaded code. Future dispatches continue
# through this external wrapper; the frozen task runtime remains untouched.
module['main'].__globals__['__file__']=__file__
module['main'](args)
