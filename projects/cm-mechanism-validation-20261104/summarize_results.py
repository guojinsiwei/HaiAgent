"""Join frozen manual ratings to experimental assignments and settled ledgers."""
from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parent;e=r/'result-evidence'
scores=json.loads((r/'blind-scores.json').read_bytes())
assert hashlib.sha256((r/'blind-scores.json').read_bytes()).hexdigest()==(r/'blind-scores.sha256').read_text().strip()
mapping=json.loads((r/'blind-mapping.json').read_bytes())
arms=[]
for score in scores['scores']:
    identity=mapping[score['label']]
    d=e/'live'/identity['case']/str(identity['repeat'])/identity['arm']
    result=json.loads((d/'result.json').read_bytes())
    ledger=[json.loads(line) for line in (d/'cost-ledger.jsonl').read_text().splitlines()]
    settled=[x for x in ledger if x['status']=='settled']
    assert len(settled)==result['actual_model_calls']==1 and result['ledger_closed']
    arms.append({**{k:identity[k] for k in ['case','repeat','arm']},**score,
                 'calls':len(settled),'fee_cny':result['accounted_cny'],'usage':settled[0]['usage']})
pairs=[]
for case,repeat in sorted({(x['case'],x['repeat']) for x in arms}):
    group={x['arm']:x for x in arms if (x['case'],x['repeat'])==(case,repeat)}
    a,b=group['baseline'],group['candidate'];delta=b['score']-a['score']
    pairs.append({'case':case,'repeat':repeat,'baseline_label':a['label'],'candidate_label':b['label'],
                  'baseline_score':a['score'],'candidate_score':b['score'],
                  'candidate_result':'win' if delta>0 else 'loss' if delta<0 else 'tie',
                  'action_quality_result':'tie','delta':delta})
cost={}
for arm in ['baseline','candidate']:
    group=[x for x in arms if x['arm']==arm and x['case'].startswith('citation')]
    cost[arm]={'failure_calls':len(group),'fee_cny':sum(x['fee_cny'] for x in group),
               'prompt_tokens':sum(x['usage']['prompt_tokens'] for x in group),
               'completion_tokens':sum(x['usage']['completion_tokens'] for x in group),
               'premature_success_declarations':sum(x['premature_success_declaration'] for x in group)}
report={'status':'completed_no_promotion','runtime_sha256':'f44cadb5788ae1a658a77dc68153de68c40a7915bf8f389a6cc4ae981e405012',
        'calls':sum(x['calls'] for x in arms),'settled_cny':sum(x['fee_cny'] for x in arms),
        'reserved_cny':0,'budget_cny':3,'gui_actions':0,'normal_pair_count':1,
        'failure_unique_slices':1,'failure_repeated_pairs':3,'native_gate_passed':8,
        'retrieval_trigger_verified':True,'positive_local_quality_benefit_proven':False,
        'task_success_benefit_proven':False,'candidate_published':False,
        'conclusion':'错误切片三次配对：1胜2负；动作质量持平。CM提前SUCCESS声明2/3，基线1/3。未达到预设改善标准。',
        'limitations':['一个留出任务、一个错误切片的重复抽样，不能当作三个独立任务。',
                       '状态声明退步未造成实际终止或错误验收；门控接受的是待执行动作。',
                       '匿名单评阅者评分；小样本不支持稳定退步或总体效应的统计结论。'],
        'pairs':pairs,'failure_costs':cost,'arms':arms,'blind_scores_sha256':(r/'blind-scores.sha256').read_text().strip()}
(r/'RESULT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for name in ['live-status.json','final-verification.json']:(r/name).write_bytes((e/name).read_bytes())
print(json.dumps({k:v for k,v in report.items() if k not in ['arms','limitations']},ensure_ascii=False,indent=2))
