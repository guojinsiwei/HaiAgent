#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
export PATH="$PWD/.runtime/node-v25.9.0-linux-x64/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$PWD/.runtime"
node --version
python3 deploy/terminalbench/validate_offline.py --project . --node "$PWD/.runtime/node-v25.9.0-linux-x64/bin/node" > audit/engineering/validation-linux-output.json 2>&1
