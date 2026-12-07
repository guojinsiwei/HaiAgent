"""Read-only ZH_B history inventory and evidence extraction. No model/GUI calls."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import socket
import zipfile


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def profiles(host):
    if host=='school':
        base=Path('/data/share/lizh639')
        return [base/'zh-b-fullgraph-reset-20261112/B',base/'zh-fullgraph-paired-20261111/B',
                base/'zh-fullgraph-paired-20261111/superseded-zh-b-20261112']
    base=Path('/mnt/data3/surf3')
    mixed=base/'gemini-gpt-3x5-20261114'
    return [mixed/'gpt-osworld-verified-20261115/runs/zh-b',
            mixed/'gemini38-osworld-verified-20261116/runs/zh-b',
            base/'osworld-migration-20261112/home/osworld-v2-batch-20261111/formal-campaign-glm-FndKRCtH/B',
            *sorted((mixed/'runs').glob('*/*/zh-b'))]


RULES={
 'user_stop':r'user.stop|user.cancel|user stop at|explicit.*stop',
 'transport':r'providerfailure|provider completion|urlerror|connection|timed out|timeouterror|http (429|50[234])|transport failed|charge remains reserved',
 'role_contract':r'contract.*reject|record rejected|role result|role failure|role.*error|invalid.*json|jsondecode|protocol',
 'environment':r'setup|snapshot|no such file|filenotfound|display|browser.*closed|docker|container|screenshot|png|resource_limit|asset|dependency',
 'evaluation':r'evaluator|evaluation failed|grading|grader|score.*failed',
 'budget':r'call.limit|step.limit|time.limit|resource.limit|budget|request.limit',
}


def audit(roots,out):
    out.mkdir(parents=True,exist_ok=False)
    records=[];problems=[];aliases=[];seen={};corpus={};roles=Counter();files=Counter()
    def evidence(text,path,kind):
        if not isinstance(text,str) or not text.strip():return
        key=sha256(text.encode()).hexdigest()
        entry=corpus.setdefault(key,dict(sha256=key,text=text,kind=kind,occurrences=0,sources=[]))
        entry['occurrences']+=1
        if len(entry['sources'])<5:entry['sources'].append(str(path))
    def load(path):
        if not path.exists():return None
        if path.stat().st_size>64*2**20:
            problems.append(dict(path=str(path),reason='over_64MiB_not_loaded'));return None
        try:
            files[path.name]+=1
            return read(path)
        except (ValueError,OSError) as exc:
            problems.append(dict(path=str(path),reason=type(exc).__name__));return None
    for root in roots:
        for path in sorted(root.rglob('result.json')) if root.exists() else []:
            resolved=path.resolve()
            if resolved in seen:
                aliases.append(dict(path=str(path),original=seen[resolved]));continue
            seen[resolved]=str(path)
            result=load(path)
            if not isinstance(result,dict) or not ({'score','official_score'}&result.keys()) or (
                not ({'task_id','task'}&result.keys()) and not result.get('error')):
                problems.append(dict(path=str(path),reason='not_episode_result'));continue
            task_id=result.get('task_id',result.get('task',path.parent.parent.name))
            score=result.get('official_score',result.get('score'))
            error=result.get('error')
            if score==1 and not error:
                records.append(dict(path=str(path),task=task_id,score=score,failed=False));continue
            text=' '.join(str(result.get(k) or '') for k in ('error','reason','stop_reason','status','stage','phase'))
            tags=[name for name,rule in RULES.items() if re.search(rule,text,re.I)]
            if score is not None and 0<score<1:tags.append('partial_score')
            episode=path.parent
            if not (episode/'trajectory.json').exists() and (episode/'episode/trajectory.json').exists():
                episode=episode/'episode'
            trajectory=load(episode/'trajectory.json')
            events=trajectory.get('events',[]) if isinstance(trajectory,dict) else []
            transitions=trajectory.get('transitions',[]) if isinstance(trajectory,dict) else []
            if not isinstance(events,list):events=[]
            if not isinstance(transitions,list):transitions=[]
            auxiliary={}
            for name in ('agent.jsonl','controller-events.jsonl','mechanisms.jsonl','transport-events.jsonl'):
                log=episode/name
                if not log.exists():continue
                if log.stat().st_size>64*2**20:
                    problems.append(dict(path=str(log),reason='over_64MiB_not_loaded'));continue
                counts=Counter()
                files[name]+=1
                with log.open() as stream:
                    for number,line in enumerate(stream,1):
                        try:entry=json.loads(line)
                        except ValueError:
                            problems.append(dict(path=str(log),line=number,reason='invalid_jsonl'));continue
                        if isinstance(entry,dict):
                            counts[str(entry.get('event',entry.get('type','record')))]+=1
                auxiliary[name]=dict(counts)
            commands=[];terminal=[]
            for transition in transitions:
                if not isinstance(transition,dict):continue
                action=transition.get('action') or {}
                if not isinstance(action,dict):continue
                command=action.get('objective_command') or (action.get('arguments') or {}).get('command')
                if isinstance(command,str):
                    commands.append(command);evidence(command,path,'executed_command')
            for event in events:
                if not isinstance(event,dict):continue
                if event.get('event') in {'task_finished','completion','verification','verdict','role_error'}:
                    terminal.append(event)
                if event.get('event')=='prediction':
                    code=(event.get('info') or {}).get('original_code')
                    if isinstance(code,str):evidence(code,path,'model_code')
            repeated={k:n for k,n in Counter(commands).items() if n>=3}
            if repeated:tags.append('repeated_command')
            if any('\n' in c.strip() or ';' in c for c in commands):tags.append('multi_statement')
            if any(str(t.get('reason','')) in {'verified','visually_accepted','accepted','solver_declared_done'} for t in terminal):
                tags.append('accepted_but_not_full_score')
            review=(trajectory.get('native_state',{}).get('review') or {}) if isinstance(trajectory,dict) else {}
            if isinstance(review,dict) and review.get('decision')=='accept' and 'accepted_but_not_full_score' not in tags:
                tags.append('accepted_but_not_full_score')
            responses=episode/'model-responses.jsonl'
            response_count=0;bad_finish=Counter();examples=[]
            if responses.exists() and responses.stat().st_size<=64*2**20:
                files['model-responses.jsonl']+=1
                with responses.open() as stream:
                    for number,line in enumerate(stream,1):
                        try:reply=json.loads(line)
                        except ValueError:
                            problems.append(dict(path=str(responses),line=number,reason='invalid_jsonl'));continue
                        response_count+=1;role=str(reply.get('role','unknown'));roles[role]+=1
                        for choice in reply.get('choices',[]):
                            finish=choice.get('finish_reason');content=(choice.get('message') or {}).get('content')
                            if finish!='stop':bad_finish[str(finish)]+=1
                            if isinstance(content,str) and 'solver' in role.lower():
                                evidence(content,path,'model_gui_reply')
                            if len(examples)<4 and (finish!='stop' or 'solver' in role.lower()):
                                examples.append(dict(role=role,finish=finish,text=content))
            if bad_finish:tags.append('non_stop_response')
            if not trajectory and not responses.exists():tags.append('no_detailed_trace')
            if not tags:tags.append('task_failure_unclassified')
            records.append(dict(path=str(path),task=task_id,failed=True,score=score,
                benchmark=result.get('benchmark') or str(root),split=result.get('split'),
                result_sha256=sha256(path.read_bytes()).hexdigest(),error=error,status=result.get('status'),
                reason=result.get('stop_reason',result.get('reason')),model_requests=result.get('model_requests'),
                gui_actions=result.get('gui_actions',result.get('actual_env_steps')),tags=tags,
                trajectory_present=isinstance(trajectory,dict),trajectory_sha256=sha256((episode/'trajectory.json').read_bytes()).hexdigest() if trajectory else None,
                event_count=len(events),transition_count=len(transitions),response_count=response_count,
                bad_finish=dict(bad_finish),repeated_commands=repeated,terminal=terminal[-4:],response_examples=examples,
                review=review if isinstance(review,dict) else {},trace_directory=str(episode),auxiliary_logs=auxiliary))
    failed=[r for r in records if r['failed']]
    report=dict(host=socket.gethostname(),roots=[dict(path=str(p),exists=p.exists(),resolved=str(p.resolve())) for p in roots],
        records=len(records),failed_or_partial=len(failed),alias_paths=len(aliases),tags=dict(Counter(t for r in failed for t in r['tags'])),
        detailed_trajectories=sum(r['trajectory_present'] for r in failed),files_read=dict(files),role_responses=dict(roles),
        corpus_entries=len(corpus),coverage_problems=problems,model_calls_by_audit=0,gui_actions_by_audit=0)
    for name,value in [('inventory.json',records),('summary.json',report),('aliases.json',aliases),('corpus.json',list(corpus.values()))]:
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    with zipfile.ZipFile(out.with_suffix('.zip'),'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for p in out.glob('*.json'):archive.write(p,p.name)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--host',choices=['school','surf'],required=True)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args();audit(profiles(args.host),args.out)
