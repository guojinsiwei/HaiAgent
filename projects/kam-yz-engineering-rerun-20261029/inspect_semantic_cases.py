from pathlib import Path
import json,sys
sys.stdout.reconfigure(encoding='utf-8')
R=Path(__file__).parent/'semantic-audit/yz-semantic-audit-20261030-103405'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
a=read(R/'analysis.json');selected={r['task']:r['selected'] for r in read(R/'cohort.json')}
tasks=sys.argv[1:] or ['460','782','115','649','244','5c1a6c3d-c1b3-47cb-9b01-8d1b7544ffa1','3b27600c-3668-4abd-8f84-7bcdebbccbdb']
for task in tasks:
    row=next(r for r in a['rows'] if r['local']==selected[task]);d=R/row['local'];c=read(d/'controller.json')
    events=c.get('events',[])
    value=dict(task=task,path=row['local'],instruction=c['instruction'],result=read(d/'result.json') if (d/'result.json').exists() else {},
        routes=c['planner'].get('routes'),route_history=c['planner'].get('history'),
        route_execution=c.get('routeExecution'),memories=c.get('memory'),
        controller_events=[e for e in events if e.get('type') in ['planner_diagnosis','route_switch_proposed','route_switch_implemented',
            'route_hypothesis_evaluated','route_goal_assessed','route_execution_unresolved','hld_gui_verdict','verification_requested','role_unavailable']],
        semantic=c.get('semanticTrace'),evidence=c.get('evidence'),monitor=c.get('feedback'),
        official_eval=read(d/'official-eval.json') if (d/'official-eval.json').exists() else {},
        proposed_answer=c.get('proposedAnswer'),goal_issues=c.get('goalIssues'),gui_controls=c.get('guiControls'))
    target=R/('case-'+task+'.json');target.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(task=task,instruction=c['instruction'],score=row['score'],steps=row['step'],
        answer=c.get('proposedAnswer'),verdict=[e['accepted'] for e in events if e.get('type')=='hld_gui_verdict'],
        route_attempts=[dict(id=x['id'],route=x['route_id'],contract=x['contract'],status=x['status'],implemented=x['implemented'],outcome=x.get('outcome'),end_reason=x.get('end_reason'))
            for x in [*c.get('routeExecution',{}).get('history',[]),c.get('routeExecution',{}).get('active') or {}] if x],
        official_eval=value['official_eval'],case_file=str(target)),ensure_ascii=False))
