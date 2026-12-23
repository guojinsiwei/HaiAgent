"""Prevalence, sensitivity and targeted double reading, reported apart from the locked estimates."""
from score import *

def run():
 base=validate()
 check=labels([H/'review.tsv'])
 rep=labels([H/'H/replication.tsv'])
 assert len(check)==8 and not set(check)&set(rep)
 meta=attach()
 x={k:grade(v,meta[k])[0] for k,v in base.items() if k[0]=='T'}
 y={k:grade(v,meta[k])[0] for k,v in dict(rep,**check).items() if k[0]=='T'}
 pairs=defaultdict(dict)
 for k,r in x.items():pairs[r['task']][r['method']]=r
 both=[(v['delta'],v['recuris']) for v in pairs.values()]
 altered={a['task'] for a,b in both if a['coverage']!=b['coverage']}
 assert altered=={v['task'] for v in check.values()}
 def repl(r):return y.get(r['id'],r)
 summary={'targeted':agreement(base,check,meta),'targeted_hash':digest(H/'review.tsv'),
          'alternate':compare([(repl(a),repl(b)) for a,b in both]),
          'without_two_installation_cases':compare([(a,b) for a,b in both if a['task'] not in ('compile-compcert','rstan-to-pystan')])}
 summary['method_counts']={}
 for m in ('delta','recuris'):
  rowsm=[r for r in x.values() if r['method']==m]
  full=[r for r in rowsm if r['coverage']==1]
  ceiling=[r for r in full if r['effective']==1 and r['reuse']==1]
  summary['method_counts'][m]=dict(short=sum(r['n']<=12 for r in rowsm),directions=sum(round(r['coverage']*3) for r in rowsm),
      first12=sum(round(r['coverage12']*3) for r in rowsm),
      full=len(full),failed_full=sum(not r['official'] for r in full),all_three=len(ceiling),
      failed_all_three=[r['task'] for r in ceiling if not r['official']])
 summary['both_full']=[a['task'] for a,b in both if a['coverage']==b['coverage']==1]
 summary['full_different_result']=[a['task'] for a,b in both if a['coverage']==b['coverage']==1 and a['official']!=b['official']]
 summary['more_actions']=sum(a['n']>b['n'] for a,b in both)
 summary['different_score_same_coverage']=sum(a['coverage']==b['coverage'] and a['official']!=b['official'] for a,b in both)
 for row in load('tb2/grade_summary.json'):
  assert not row['exception'] and row['budget']==dict(requests=400,tools=600,seconds=7200,estimatePeakCny=50)
  assert row['provider']==[['api-cn.relaycore.cn','gpt-6.2-sol']]
 versions={}
 for dataset in ('tb2','extra'):
  for method in {r['method'] for r in load(dataset+'/manifest.json')}:
   group=[r for r in load(dataset+'/manifest.json') if r['method']==method and r['score']!=None]
   c=Counter()
   for r in group:
    for role,model,version,snap,fp,n in r['identities']:c[(model,version,snap,fp)]+=n
   versions[dataset+'/'+method]={'requested':sum((Counter(r['requested']) for r in group),Counter()),'identities':[[*k,v] for k,v in c.items()]}
 summary['versions']=versions
 summary['audit_differences']=[]
 for k,b in {**rep,**check}.items():
  a=base[k]
  if a['d']!=b['d'] or a['w']!=b['w']:
   summary['audit_differences'].append({'id':k,'primary':[a['d'],a['w']],'secondary':[b['d'],b['w']]})
 (H/'diagnostics.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
 for key in ['coverage','coverage12','effective','reuse']:
  print(key,[(v['delta'],v['recuris']) for v in [summary['alternate'][key],summary['without_two_installation_cases'][key]]])
 print(summary['targeted']['direction'],versions)
if __name__=='__main__':run()
