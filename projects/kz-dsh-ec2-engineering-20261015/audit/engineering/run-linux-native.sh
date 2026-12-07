#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
source_root="$PWD"
scratch=$(mktemp -d /tmp/kz-engineering-20261015.XXXXXXXX)
printf '%s\n' "$scratch" > audit/engineering/linux-test-copy.txt
tar -xf .runtime/linux-test-source.tar -C "$scratch"
ln -s "$source_root/node_modules" "$scratch/node_modules"
mkdir "$scratch/.runtime"
ln -s "$source_root/.runtime/node-v25.9.0-linux-x64/bin/node" "$scratch/.runtime/node"
export PATH="$scratch/.runtime:$PATH"
export PYTHONDONTWRITEBYTECODE=1
export TMPDIR="$scratch/.runtime"
cd "$scratch"
set +e
python3 deploy/terminalbench/validate_offline.py --project . --node "$scratch/.runtime/node" > validation-linux-output.json 2>&1
result=$?
set -e
cp validation-linux-output.json "$source_root/audit/engineering/validation-linux-native-output.json"
for name in node-engineering.log python-engineering.log deadline-engineering.log validation.json; do
  if [ -f "deploy/terminalbench/$name" ]; then
    cp "deploy/terminalbench/$name" "$source_root/audit/engineering/linux-$name"
  fi
done
tail -n 40 validation-linux-output.json
exit "$result"
