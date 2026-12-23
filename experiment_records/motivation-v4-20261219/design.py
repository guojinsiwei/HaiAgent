"""Assignment template only. No model, SSH or benchmark execution. IDs are anonymous slots."""
import random,csv,hashlib
from pathlib import Path
from collections import Counter
from itertools import product
D=Path(__file__).resolve().parent
rng=random.Random(20261219)
rows=[]
for bench in ['AppWorld','TB2.1','SWE-Verified','SWE-Pro','LongCLI']:
    for j in range(1,7):
        slot=bench+'-'+str(j).zfill(2)
        seeds=rng.sample(range(100000,999999999),4)
        execution_seed=rng.choice(seeds)
        for state,T,arm,seed in product(['early','stable','changed'],[0.3,1.0],['none','prior','neutral'],seeds):
            key=hashlib.sha256(repr([slot,state,T,arm,seed]).encode()).hexdigest()[:14]
            rows.append(dict(slot=slot,state=state,propose_T=T,hint=arm,seed=seed,blind_id=key,execute5=int(seed==execution_seed),execution_T=0.3))
rng.shuffle(rows)
assert len(set(x['blind_id'] for x in rows))==len(rows)==2160
assert sum(x['execute5'] for x in rows)==540
assert set(Counter(x['slot'] for x in rows).values())=={72}
with (D/'assignments.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
print(len(rows),sum(x['execute5'] for x in rows))
