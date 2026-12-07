from pathlib import Path
source = Path(__file__).resolve().parent/'v012-loop6-cap400-20261201/diagnose.py'
code = source.read_text().replace('/mnt/data3/surf3/thld-v2-v012-loop6-cap400-20261201','/mnt/data3/surf3/thld-v2-low16k-pair2-20261201')
code = code.replace("print(json.dumps(rows))", "print(json.dumps([{'task':r['task'],'error':r.get('result',{}).get('error'),'status':r.get('result',{}).get('status')} for r in rows]))")
exec(compile(code,str(source),'exec'))
