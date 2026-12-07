"""Rerun the five provider/preflight-affected V8 tasks in fresh attempts."""
from pathlib import Path
import ast, base64, json, subprocess

work = Path(__file__).resolve().parents[2]
out = work / 'HLD_cli/verification/v8-recovery5-20261201'
out.mkdir(exist_ok=True)
first = json.loads((work / 'HLD_cli/verification/v8-random5-20261201/selection.json').read_text())
chosen = ['feal-differential-cryptanalysis', 'db-wal-recovery',
          'extract-moves-from-video', 'train-fasttext', 'make-doom-for-mips']
audit = json.loads((work / 'reports/hld-recuris-interaction-audit-20261022/audit.json').read_text())
selection = {
    'population': first['population'], 'selected': chosen,
    'method': 'User-authorized fresh attempts for five provider/preflight-affected tasks',
    'historical_v7': [r for r in audit['tb89_records'] if r['arm'] == 'hld' and r['task'] in chosen],
}
(out / 'selection.json').write_text(json.dumps(selection, indent=2), encoding='utf-8')
source = ast.parse((Path(__file__).parent / 'deploy-v8-random5.py').read_text())
remote = next(ast.literal_eval(n.value) for n in source.body
              if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'remote' for t in n.targets))
remote = remote.replace("root=home/'tb2-hld-v8-random5-20261201'", "root=home/'tb2-hld-v8-recovery5-20261201'")
remote = remote.replace("root=root.with_name(root.name+'-r1')", """
for prior in ['tb2-hld-v8-random5-20261201-r1', 'tb2-hld-v8-extra3-20261201']:
 h=json.loads((home/prior/'health.json').read_text())
 assert not h.get('active'), ('Previous campaign still active', prior)
""")
remote = remote.replace('tb2v8r5-', 'tb2v8rec5-').replace('39831', '40031').replace('39832', '40032')
remote = remote.replace('Fresh random five V8 trials versus historical V7 selected effective attempts; temporal comparison, not concurrent paired runs',
                        'Five fresh V8 recovery attempts versus historical V7; original failures and unknown charges retained separately')
cmd = "python3 -c \"import base64;exec(base64.b64decode('" + base64.b64encode(remote.encode()).decode() + "'))\""
r = subprocess.run(['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12',
                    '-i', 'C:/Users/54177/.ssh/cubestudio_notebook', 'lizh639@172.16.108.236', cmd],
                   input=json.dumps(selection), capture_output=True, text=True, timeout=240)
print(r.stdout)
print(r.stderr[-2200:])
r.check_returncode()
(out / 'deployed.json').write_text(r.stdout, encoding='utf-8')
