"""Re-score the historical overlap separately. No pooling with GPT trials."""
from score import *
from legacy_blind import R
def main():
 files=sorted(R.glob('labels*.tsv'))
 v=labels(files,'legacy/')
 index=load('legacy/index.json')
 assert set(v)==set(index) and len(index)==28
 manifest=load('legacy/manifest.json')
 results=[]
 windows=[]
 times=timing('legacy')
 for k,a in sorted(v.items()):
  task,n=index[k]
  meta=next(r for r in manifest if r['task']==task)
  row,w=grade(a,('legacy',task,'recuris',int(meta['score']),n,times[task,'recuris']))
  results.append(row);windows.extend(w)
 save('legacy/trials.csv',results)
 save('legacy/windows.csv',windows)
 mainrows=list(csv.DictReader((H/'trials.csv').open(encoding='utf-8-sig')))
 common={r['task'] for r in results}
 assert len(common)==28
 comparison={}
 for m in ['delta','recuris']:
  tmp=[r for r in mainrows if r['dataset']=='tb2' and r['task'] in common and r['method']==m]
  assert len(tmp)==28
  comparison[m]={k:avg(float(r[k]) for r in tmp if r[k]!='') for k in ('official','coverage','effective','reuse')}
 summary=dict(legacy=aggregate(results),same_task_gpt=comparison,counts=Counter(w['timing'] for w in windows),
   labels={f.name:digest(f) for f in files},hashes={name:digest(R/name) for name in ['traces.jsonl','turns.json','manifest.json']})
 (R/'results.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
 print(summary['legacy'],summary['counts'],comparison)
if __name__=='__main__':main()
