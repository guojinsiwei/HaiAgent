"""Run inherited baseline/candidate suites in the same local dependency scope."""
from pathlib import Path
import json, re, shutil, subprocess, sys

root=Path(__file__).resolve().parents[1]
baseline=root/'.runtime/historical-baseline'
source=root.parent/'outputs/HaiAgent-sync-20261026/projects/tb2-hld-mechanism-ab10-20261022/baseline'
baseline.mkdir(parents=True,exist_ok=True)
for name in ['src','tests']:
    shutil.copytree(source/name,baseline/name,dirs_exist_ok=True)
shutil.copy2(source/'package.json',baseline/'package.json')
out={}
for name,folder in [('baseline',baseline),('candidate',root)]:
    files=sorted(str(p) for p in (folder/'tests').glob('*.test.mjs'))
    saved=root/'verification'/f'{name}-suite.txt'
    if '--reanalyse' in sys.argv:
        log=saved.read_text(encoding='utf-8');exit_code=1 if re.search(r'ℹ fail [1-9]',log) else 0
    else:
        result=subprocess.run(['node','--test',*files],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
        log=result.stdout+'\n'+result.stderr;exit_code=result.returncode
        saved.write_text(log,encoding='utf-8')
    # Per-subtest names remove filesystem paths and duration; compare named failures.
    lines=[re.sub(r'\s+\([\d.]+ms\)$','',line.strip()) for line in log.splitlines() if line.startswith('✖ ')]
    lines=[line.replace(str(folder/'tests'),'<tests>') for line in lines]
    out[name]={'exit_code':exit_code,'counts':re.findall(r'ℹ (?:tests|pass|fail) \d+',log),'failures':sorted(set(lines))}
out['new_failures']=sorted(set(out['candidate']['failures'])-set(out['baseline']['failures']))
(root/'verification/suite-comparison.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=True))
