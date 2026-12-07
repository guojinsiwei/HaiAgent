"""Read-only status for the lower-context pair."""
from pathlib import Path
source = Path(__file__).resolve().parent/'v012-loop6-cap400-20261201/status.py'
code = source.read_text().replace('/mnt/data3/surf3/thld-v2-v012-loop6-cap400-20261201','/mnt/data3/surf3/thld-v2-low16k-pair2-20261201')
exec(compile(code,str(source),'exec'))
