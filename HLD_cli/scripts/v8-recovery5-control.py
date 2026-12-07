"""Control only the new five-task V8 recovery campaign."""
from pathlib import Path

source = (Path(__file__).parent / 'v8-random5-control.py').read_text()
source = source.replace('tb2-hld-v8-random5-20261201-r1', 'tb2-hld-v8-recovery5-20261201')
source = source.replace('verification/v8-random5-20261201/status.json', 'verification/v8-recovery5-20261201/status.json')
exec(compile(source, str(Path(__file__)), 'exec'))
