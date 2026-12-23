#!/bin/sh
# One-time deployment on surf3 after the active read-only preflight has completed.
set -eu
umask 077
cd /mnt/data3/surf3/delta-r9-20261216
export PATH="$PWD:$PWD/assets/node/bin:$PATH" PYTHONPATH="$PWD:$PWD/finish"
test ! -e campaign.json && test ! -e armed9.json && test ! -e runs || exit 9
test ! -e HOLD && test ! -e USER-STOP && test ! -e STOP || exit 10
exec 9>launcher.lock
flock -n 9
while ! grep -q '^CHECKPOINTS ' logs/bound.log; do
    if grep -q 'Traceback (most recent call last)' logs/bound.log; then exit 11; fi
    test ! -e HOLD && test ! -e USER-STOP && test ! -e STOP || exit 10
    sleep 4
done
venv/bin/python -B -m unittest -q test_learn9
node --test tail9.test.mjs
venv/bin/python -B -u run9.py check
exec venv/bin/python -B -u run9.py start
