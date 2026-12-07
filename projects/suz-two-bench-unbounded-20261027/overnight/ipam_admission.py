"""Requeue only proven default-network-pool failures once, preserving evidence."""
import hashlib,json,pathlib,time
MARKER='all predefined address pools have been fully subnetted'
def matches(row,artifacts):
    return row.get('stage')=='engineering_failure' and not row.get('ipam_repair_applied') and row.get('engineering_overlay')!='private-ipam-r7' and MARKER in (str(row.get('error',''))+' '+str(row.get('status',''))+' '+artifacts)
def admit_failures(queue,jobs,state,output):
    count=0
    for key,row in list(state['rows'].items()):
        job=jobs[int(key)]
        if job['benchmark']!='webarena_verified' or row.get('stage')!='engineering_failure':continue
        directory=output(job);texts=[]
        for name in ['deployment.json','worker-status.json']:
            path=directory/name
            if path.is_file():texts.append(path.read_text(errors='replace')[-6000:])
        if not matches(row,' '.join(texts)):continue
        result=directory/'result.json'
        proof=dict(time=time.time(),job=job,prior_queue_record=row,original_directory=str(directory),original_result_sha256=hashlib.sha256(result.read_bytes()).hexdigest() if result.exists() else None,reason='Explicit default Docker address-pool exhaustion; independent private /28 allocation validated',original_budget_unchanged=True,no_task_hints=True)
        path=queue/'engineering-repair-history/private-ipam-r7'/(key+'.json');path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(proof,indent=2))
        state['rows'][key]=dict(stage='pending',ipam_repair_applied=True,engineering_repair_revision=row.get('engineering_repair_revision'),previous_failure=proof)
        count+=1
    return count
