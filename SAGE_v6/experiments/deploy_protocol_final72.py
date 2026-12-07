"""Independent patch deployment and explicit continuation of the 72-task design."""
import json
from pathlib import Path
import sys
import deploy_retrain72 as d

d.NAMES={a:f'sage-{a}-protocolfinal72-20261126' for a in ('v5','v6')}
OUT=d.OUT/'repair4'
OUT.mkdir(exist_ok=True)


def main():
    action=sys.argv[1]
    if action=='start':
        result=d.run(d.START,json.dumps([d.REMOTE+d.NAMES[a] for a in ('v5','v6')]),timeout=60)
    else:
        package=[d.build(a,json.loads(d.SOURCE.read_text(encoding='utf-8'))) for a in ('v5','v6')]
        for item in package:
            arm=item['arm'];project=d.WORKSPACE/f'SAGE_{arm}';files=item['files']
            config=json.loads(files['deployment.json'])
            previous=d.REMOTE+(f'sage-{arm}-protocolgate72-20261126' if arm=='v5' else f'sage-{arm}-repair72-20261126')
            config.update(resume_from=previous,training_entry=config['coordinator'],coordinator='resume_campaign.py')
            item['reference']=previous
            files['deployment.json']=json.dumps(config,indent=2)
            for name in ['proposal_protocol.py','test_proposal_protocol.py','training_resume.py','test_training_resume.py','resume_campaign.py']:
                files[name]=(project/'experiments'/name).read_text(encoding='utf-8')
            plan_name='matched-plan.json' if arm=='v5' else 'learning-plan.json'
            plan=json.loads(files[plan_name])
            plan['imported_trajectory_policy']='Reuse only complete known-cost historical TRAIN trajectories under identical workflow IDs; source hashes and original runtime comparison keys retained. Protocol failures rerun. All development, confirmation and test execute under repaired runtime.'
            plan['continuation_from']=previous
            plan['protocol']='72 learning tasks with verified historical training evidence; fresh paired 18-task development under patched runtime; one 18-task final confirmation; 66 frozen test.'
            plan['selection_amendment']='paired-official-score-v2: protocol warnings do not veto complete official outcomes. All official zeros and known project usage remain included; local policy limits block promotion; incomplete engineering results hold. Rule amended after protocol audit; historical scores are not reclassified or published.'
            files[plan_name]=json.dumps(plan,indent=2)
            (OUT/f'{arm}-plan.json').write_text(files[plan_name],encoding='utf-8')
        code=d.DEPLOY.replace("coordinator=json.loads((r/'deployment.json').read_text())['coordinator']", "coordinator=json.loads((r/'deployment.json').read_text())['training_entry']")
        code=code.replace("'test_selection_gate','-v'", "'test_selection_gate','test_proposal_protocol','test_training_resume','-v'")
        result=d.run(code,json.dumps(package,ensure_ascii=False),timeout=300)
    (OUT/(action.upper()+'.json')).write_text(result,encoding='utf-8')
    records=json.loads(result)
    print(json.dumps([{k:v for k,v in row.items() if k!='checks'} for row in records],indent=2))
    if action!='start':
        for row in records:
            for check in row['checks']:
                if check['returncode']:print(check['stderr'],check['stdout'])


if __name__=='__main__':main()
