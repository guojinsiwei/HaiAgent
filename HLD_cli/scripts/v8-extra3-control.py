from pathlib import Path
source=Path(__file__).parent/'v8-random5-control.py'
code=source.read_text().replace('/mnt/sdb/home/lizh639/tb2-hld-v8-random5-20261201-r1','/mnt/sdb/home/lizh639/tb2-hld-v8-extra3-20261201').replace('verification/v8-random5-20261201/status.json','verification/v8-extra3-20261201/status.json')
exec(compile(code,str(source),'exec'))
