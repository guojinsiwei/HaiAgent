"""One bounded learning attempt over distinct, frozen training trajectories."""
from pathlib import Path
import copy
import json
import re
import subprocess
from .collaboration_learning import (_bytes, _hash, _write, _command, _system,
    _parse_output, build_learning_input, _reference_contract, _eligible_indices,
    text_only_trace, _coordination_event, _workflow_review_contract, _normalize_workflow_output,
    read_graded_outcome)


def outcome_support(snapshot, data):
    """Derive exact Monitor citation options; no task success inference."""
    accepted=set(_eligible_indices(snapshot,data))
    rows=[]
    for evidence in sorted(data['evidence'],key=lambda row:row['id']):
        eid=evidence['id'];value=evidence['value'];supports=[]
        if value.get('executed') is True and value.get('complete') is True and value.get('receipt_status') in ('success','unknown'):
            for feedback in data['feedback']:
                raw=feedback['value'];latest=raw.get('latest_action') or {}
                if raw.get('role')!='monitor' or latest.get('evidence_id')!=eid or latest.get('outcome') not in ('effective','ineffective'):continue
                events=sorted(row['index'] for row in data['events'] if row['index'] in accepted and
                    row['value'].get('role')=='monitor' and row['value'].get('step')==raw.get('step'))
                if events:supports.append({'outcome':latest['outcome'],'feedback_index':feedback['index'],'event_indices':events})
        rows.append({'evidence_id':eid,'allowed_outcomes':['unknown']+[outcome for outcome in ('effective','ineffective')
            if any(row['outcome']==outcome for row in supports)],'supports':supports})
    return rows


def build_evidence_input(snapshot, sha, limit, learning_context=None):
    """Reserve complete feedback and its original anchors within the same input cap."""
    base=build_learning_input(snapshot,sha,[],limit,learning_context)
    feedback=[{'index':index,'value':text_only_trace(value)} for index,value in enumerate(snapshot.get('feedback',[]))
        if value.get('role')=='monitor' and isinstance(value.get('latest_action'),dict)]
    accepted=set(_eligible_indices(snapshot,{'events':[{'index':i} for i in range(len(snapshot['events']))]}))
    terminal=[i for i,event in enumerate(snapshot['events']) if event.get('type')=='halt' and event.get('reason')==snapshot['halted']]
    # If a pathological trace has too many full feedback rows, omit the oldest
    # complete rows explicitly; never invent a compact substitute for their text.
    for omitted in range(len(feedback)+1):
        data=copy.deepcopy(base);selected=feedback[omitted:]
        protected_events=set(terminal);protected_evidence=set()
        for row in selected:
            value=row['value'];eid=value['latest_action'].get('evidence_id')
            if eid in snapshot.get('evidence',{}):protected_evidence.add(eid)
            protected_events.update(i for i in accepted if snapshot['events'][i].get('role')=='monitor' and
                snapshot['events'][i].get('step')==value.get('step'))
        # Retain an accepted native anchor and a coordination anchor even when
        # complete feedback consumes the space originally used by role inputs.
        native=_eligible_indices(snapshot,base)
        if native:protected_events.add(native[-1])
        coordination=[row['index'] for row in base['events'] if _coordination_event(row['value'])]
        if coordination:protected_events.add(coordination[-1])
        events={row['index']:row for row in data['events']}
        for i in protected_events:events[i]={'index':i,'value':text_only_trace(snapshot['events'][i])}
        evidence={row['id']:row for row in data['evidence']}
        for eid in protected_evidence:evidence[eid]={'id':eid,'value':text_only_trace(snapshot['evidence'][eid])}
        data.update(events=sorted(events.values(),key=lambda row:row['index']),
            evidence=sorted(evidence.values(),key=lambda row:row['id']),feedback=copy.deepcopy(selected))
        data['terminal_facts']={'halted':snapshot['halted'],'halt_event_indices':terminal}
        removable=[]
        for group,key,protected in [('events','index',protected_events),('evidence','id',protected_evidence)]:
            removable.extend((len(_bytes(row)),group,row[key]) for row in data[group] if row[key] not in protected)
        removable.sort(reverse=True)
        while True:
            data['outcome_support']=outcome_support(snapshot,data)
            data['coverage'].update(events_omitted=len(snapshot['events'])-len(data['events']),
                evidence_omitted=len(snapshot.get('evidence',{}))-len(data['evidence']),
                feedback_total=len(feedback),feedback_omitted=omitted)
            if any(data['coverage'].get(key,0) for key in ('events_omitted','evidence_omitted','feedback_omitted')):
                data['coverage']['complete']=False
            if len(_bytes(data).decode('utf-8'))<=limit:return data
            if not removable:break
            _,group,identifier=removable.pop(0);key='index' if group=='events' else 'id'
            data[group]=[row for row in data[group] if row[key]!=identifier]
    raise ValueError('task header and provenance anchors exceed learning input cap')


def load_historical_sources(registry, manifest, learning_context, current_sources):
    """Reopen original training snapshots; notes alone never become source evidence."""
    training={row['id'] for row in manifest['tasks'] if row['split']=='train'}
    current={row['snapshot_sha256'] for row in current_sources};seen=set();sources=[]
    for note in (learning_context or {}).get('hypotheses',[]):
        for citation in note['experience']['sources']:
            sha=citation['snapshot_sha256']
            if sha in seen or sha in current:continue
            if len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha):
                raise ValueError('invalid historical source hash')
            if citation['task_id'] not in training:raise ValueError('historical source is not training data')
            raw=(Path(registry)/'sources'/f'{sha}.json').read_bytes();snapshot=json.loads(raw)
            if _hash(raw)!=sha or raw!=_bytes(snapshot) or snapshot['taskId']!=citation['task_id']:
                raise ValueError('historical source hash/task mismatch')
            sources.append({'task_id':snapshot['taskId'],'snapshot':snapshot,'snapshot_sha256':sha})
            seen.add(sha)
    return sources


def historical_evidence_input(source, citations):
    """Keep cited original rows and their same-step coordination context together."""
    snapshot=source['snapshot'];sha=source['snapshot_sha256']
    if _hash(_bytes(snapshot))!=sha:raise ValueError('historical snapshot hash mismatch')
    if not snapshot.get('halted') or not any(e.get('type')=='halt' and e.get('reason')==snapshot['halted'] for e in snapshot['events']):
        raise ValueError('historical trajectory is not sealed')
    indices={i for c in citations for i in c['event_indices']};required=set(indices)
    ids={i for c in citations for i in c['evidence_ids']}
    if any(type(i) is not int or i<0 or i>=len(snapshot['events']) for i in indices):
        raise ValueError('historical event index missing')
    if any(i not in snapshot.get('evidence',{}) for i in ids):raise ValueError('historical evidence missing')
    steps={snapshot['events'][i].get('step') for i in indices}
    indices.update(i for i,event in enumerate(snapshot['events']) if event.get('step') in steps)
    terminal=[i for i,e in enumerate(snapshot['events']) if e.get('type')=='halt' and e.get('reason')==snapshot['halted']]
    indices.update(terminal)
    data={'schema_version':1,'source_sha256':sha,
        'task':{key:snapshot.get(key) for key in ('taskId','instruction','step','current','halted')},
        'source_kind':'historical_controller_snapshot','official_success':None,
        'existing_experiences':[], 'experience_groups':{'task':[],'collaboration':[],'legacy':[]},
        'existing_workflow':copy.deepcopy(snapshot['collaborationEvolution'].get('workflow')),
        'existing_execution_policy':copy.deepcopy(snapshot['collaborationEvolution'].get('execution_policy')),
        'events':[{'index':i,'value':text_only_trace(snapshot['events'][i])} for i in sorted(indices)],
        'evidence':[{'id':i,'value':text_only_trace(snapshot['evidence'][i])} for i in sorted(ids)],
        'feedback':[{'index':i,'value':text_only_trace(row)} for i,row in enumerate(snapshot.get('feedback',[]))
            if row.get('role')=='monitor' and (row.get('latest_action') or {}).get('evidence_id') in ids],
        'role_io':[], 'terminal_facts':{'halted':snapshot['halted'],'halt_event_indices':terminal},
        'coverage':{'complete':False,'events_total':len(snapshot['events']),
            'events_omitted':len(snapshot['events'])-len(indices),'screenshots_supplied':False}}
    # Large role-input records at the cited step are optional context. Retain
    # every actual citation and terminal row before spending space on them.
    required.update(terminal)
    for row in sorted(data['events'],key=lambda r:len(_bytes(r)),reverse=True):
        if len(_bytes(data).decode('utf-8'))<=24000:break
        if row['index'] not in required:data['events'].remove(row)
    data['coverage']['events_omitted']=len(snapshot['events'])-len(data['events'])
    data['outcome_support']=outcome_support(snapshot,data)
    return data


def attach_history(data, manifest, learning_context, historical_sources, max_chars=240000):
    """Pack whole notes with rehydrated evidence in the shared context budget.

    The registry retains the complete pool. Packing never removes stored evidence.
    """
    if learning_context is None:return
    training={r['id'] for r in manifest['tasks'] if r['split']=='train'}
    available={row['snapshot_sha256']:row for row in historical_sources}
    current={data['source_sha256'],*(r['source_sha256'] for r in data['batch_trajectories'])}
    notes=learning_context.get('hypotheses',[])
    data['learning_context']={**copy.deepcopy(learning_context),'hypotheses':[]}
    data['historical_trajectories']=[];data['historical_reference_contracts']=[]
    data['history_coverage']={'hypotheses_total':len(notes),'hypotheses_supplied':0,
        'hypotheses_omitted':len(notes),'historical_sources_supplied':0,
        'omission_reason':'whole records exceed shared input budget'}
    selected=[]
    for note in notes:
        proposed=selected+[note];citations={}
        for item in proposed:
            for c in item['experience']['sources']:
                if c['snapshot_sha256'] in current:continue
                if c['task_id'] not in training:raise ValueError('historical source is not training data')
                if c['snapshot_sha256'] not in available:raise ValueError('historical original snapshot missing')
                citations.setdefault(c['snapshot_sha256'],[]).append(c)
        historical=[historical_evidence_input(available[sha],refs) for sha,refs in citations.items()]
        contracts=[_reference_contract(available[row['source_sha256']]['snapshot'],row) for row in historical]
        candidate=copy.deepcopy(data)
        candidate['learning_context']['hypotheses']=copy.deepcopy(proposed)
        candidate['historical_trajectories']=historical;candidate['historical_reference_contracts']=contracts
        candidate['history_coverage'].update(hypotheses_supplied=len(proposed),hypotheses_omitted=len(notes)-len(proposed),
            historical_sources_supplied=len(historical))
        if len(_bytes(candidate).decode('utf-8'))>max_chars:continue
        data.clear();data.update(candidate);selected=proposed
    data['coverage'].update(collaboration_hypotheses_total=len(notes),
        collaboration_hypotheses_omitted=len(notes)-len(selected))
    if len(selected)!=len(notes):data['coverage']['complete']=False
    if len(_bytes(data).decode('utf-8'))>max_chars:raise ValueError('batch history metadata exceeds total cap')


def build_batch_input(manifest, sources, per_task_chars=24000, learning_context=None, historical_sources=None,
                      reserve_history_search=False):
    """sources: [{task_id, snapshot, snapshot_sha256}]. No held-out outcomes."""
    rows=manifest['tasks']; ids=[r['id'] for r in rows]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate manifest task')
    training={r['id']:r for r in rows if r['split']=='train'}
    plan=manifest['evolution_plan']; minimum=plan['min_distinct_training_tasks']
    if not 2<=minimum<=16 or not minimum<=len(sources)<=16:raise ValueError('insufficient distinct training trajectories')
    # Reserve room for batch citation contracts and policy metadata at 10+ tasks.
    has_history=bool((learning_context or {}).get('hypotheses'))
    trace_budget=140000 if has_history or reserve_history_search else 210000
    per_task_chars=min(per_task_chars,trace_budget//len(sources))
    seen=set();domains=set();inputs=[];contracts=[];version=None
    for row in sources:
        task_id=row['task_id'];snapshot=row['snapshot'];sha=row['snapshot_sha256']
        if task_id not in training or task_id in seen:raise ValueError('held-out or duplicate task in learning batch')
        if snapshot.get('taskId')!=task_id or _hash(_bytes(snapshot))!=sha:raise ValueError('batch source hash/task mismatch')
        if not snapshot.get('halted') or not any(e.get('type')=='halt' and e.get('reason')==snapshot['halted'] for e in snapshot['events']):
            raise ValueError('batch requires sealed task trajectories')
        pinned=snapshot.get('collaborationEvolution')
        if not pinned or pinned.get('workflow',{}).get('hook')!='agent_main':raise ValueError('batch requires pinned main workflow')
        if version is None:version=pinned
        if pinned!=version:raise ValueError('mixed parent versions in learning batch')
        seen.add(task_id);domains.add(training[task_id]['domain'])
        # Shared unpublished notes belong to the outer request. Duplicating them
        # per trajectory wastes the cap and obscures their historical provenance.
        data=build_evidence_input(snapshot,sha,per_task_chars)
        if row.get('graded_outcome') is not None:
            data['graded_outcome'] = row['graded_outcome']
        if not _eligible_indices(snapshot,data):raise ValueError('source has no supplied accepted event')
        inputs.append(data);contracts.append(_reference_contract(snapshot,data))
    if len(domains)<plan['min_domains']:raise ValueError('insufficient application coverage')
    data=inputs[0];data['batch_trajectories']=inputs[1:]
    data['batch_reference_contracts']=contracts
    data['batch_policy']={'workflow_support':'source_grounded_hypothesis',
        'distinct_training_tasks':len(seen),'domains':sorted(domains)}
    attach_history(data,manifest,learning_context,historical_sources or [],
                   max_chars=198000 if reserve_history_search else 240000)
    if len(_bytes(data).decode('utf-8'))>240000:raise ValueError('batch input exceeds total cap')
    return data


def retrieve_history(data, manifest, files, terms):
    """Rank all prior scored training traces and supply a few citable excerpts."""
    training={row['id'] for row in manifest['tasks'] if row['split']=='train'}
    supplied={row['task']['taskId'] for row in
              [data,*data['batch_trajectories'],*data.get('historical_trajectories',[])]}
    def tokens(value):
        return set(re.findall(r'[\w-]{3,}',value.casefold()))

    query=tokens(' '.join(terms))
    def match(row):
        return len(query & tokens(json.dumps(text_only_trace(row),ensure_ascii=False)))

    ranked=[]
    for filename in files:
        raw=Path(filename).read_bytes()
        snapshot=json.loads(raw)
        task_id=snapshot['taskId']
        halted=snapshot.get('halted')
        if (task_id not in training or raw!=_bytes(snapshot) or not halted or
            not any(event.get('type')=='halt' and event.get('reason')==halted for event in snapshot['events'])):
            raise ValueError('history search requires canonical sealed training data')
        if task_id in supplied:
            continue
        rows=[*snapshot['events'],*snapshot.get('feedback',[])]
        scores=[match(row) for row in rows]
        if scores and max(scores)>0:
            ranked.append((max(scores),sum(sorted(scores,reverse=True)[:3]),task_id,filename,_hash(raw)))
    accepted=[]
    for _,_,task_id,filename,sha in sorted(ranked,key=lambda row:row[:3],reverse=True):
        if task_id in supplied:
            continue
        raw=Path(filename).read_bytes()
        if _hash(raw)!=sha:
            raise ValueError('historical source changed during search')
        snapshot=json.loads(raw)
        events=snapshot['events']
        matched=sorted((i for i,row in enumerate(events) if match(row)),
                       key=lambda i:match(events[i]),reverse=True)[:3]
        feedback=[row for row in snapshot.get('feedback',[]) if row.get('role')=='monitor' and match(row)]
        feedback=sorted(feedback,key=match,reverse=True)[:3]
        steps={row.get('step') for row in feedback if row.get('step') is not None}
        matched.extend(i for i,row in enumerate(events) if row.get('step') in steps and
                       (row.get('type')=='role_applied' or _coordination_event(row)))
        ids={(row.get('latest_action') or {}).get('evidence_id') for row in feedback}
        excerpt=historical_evidence_input({'snapshot':snapshot,'snapshot_sha256':sha},
            [{'event_indices':sorted(set(matched)),
              'evidence_ids':sorted(ids & set(snapshot.get('evidence',{})))}])
        outcome = read_graded_outcome(Path(filename).parent, task_id)
        if outcome is not None:
            excerpt['graded_outcome'] = outcome
        contract=_reference_contract(snapshot,excerpt)
        candidate=copy.deepcopy(data)
        candidate.setdefault('historical_trajectories',[]).append(excerpt)
        candidate.setdefault('historical_reference_contracts',[]).append(contract)
        candidate.setdefault('retrieved_history_sha256',[]).append(sha)
        if len(_bytes(candidate).decode('utf-8'))>240000:
            continue
        data.update(candidate)
        supplied.add(task_id)
        accepted.append(filename)
        if len(accepted)==3:
            break
    return accepted


def learning_lanes(arm):
    from .online_ablation import _check
    _check(arm)
    return tuple(lane for lane in ('task','workflow')
                 if not (lane=='task' and arm=='without_task')
                 and not (lane=='workflow' and arm=='without_collaboration'))


def _lane_system(system, lane):
    if lane is None:return system
    if lane=='task':
        # Do not show graph/policy generation as a competing output objective.
        start=system.index('You may also propose a complete replacement execution_policy')
        end=system.index('All condition/avoid_when/lesson/role texts must be nonempty.',start)
        system=system[:start]+system[end:]
        system=system.split('\nReturn the learner schema only:')[0]
        system=system.replace('You are the task-end experience and workflow learner.',
            'You are the independent task-experience learning function.')
        system=system.replace('Classify every newly proposed experience with kind:"task" or kind:"collaboration".',
            'Every proposed experience must have kind:"task".')
        system=system.replace('kind:"task"|"collaboration"','kind:"task"')
        system=system.replace('Collaboration experiences describe observed information gaps, role handoffs, sequencing or retries;\n'
            'they are retained for task-end workflow learning and never directly retrieved into a solving role\'s prompt.\n','')
        system+='''
This invocation has ONE purpose: conditional reusable task lessons for future execution.
Do not assess or propose workflow changes, collaboration lessons, or execution policies.
Return only experiences, retire_ids and reason. Do not return workflow_decision,
workflow, workflow_patch, workflow_sources, execution_policy or policy_sources.
Retire only supplied kind=task experiences. Another independent call handles collaboration.
Its output is unavailable here and cannot be assumed. Empty task output is allowed.
'''
    else:
        system=system.replace('You are the task-end experience and workflow learner.',
            'You are the independent collaboration and workflow learning function.')
        system=system.replace('Classify every newly proposed experience with kind:"task" or kind:"collaboration".',
            'Every proposed experience must have kind:"collaboration". Task lessons are not an output of this invocation.')
        system=system.replace('kind:"task"|"collaboration"','kind:"collaboration"')
        system=system.replace('Task experiences describe reusable task prerequisites, errors and checks for future execution.\n','')
        system+='''
This invocation has ONE purpose: improve Agent coordination and executable workflow.
Summarize collaboration evidence and explicitly review the current graph, including
calling conditions and handoffs. Do not output task-solving lessons. A task-memory
update from another invocation cannot substitute for this graph review; its output
is unavailable here and cannot be assumed. A justified no_change remains allowed.
Retire only supplied kind=collaboration experiences. Keep the original validation gates.
'''
    return system


def _validate_lane_proposal(lane, proposal, current):
    if lane is None:return
    kind='task' if lane=='task' else 'collaboration'
    if any(row.get('kind')!=kind for row in proposal.get('experiences',[])):
        raise ValueError(f'{lane} learning cannot propose another experience kind')
    if lane=='task' and any(key in proposal for key in ('workflow','execution_policy')):
        raise ValueError('task learning cannot modify workflow or execution policy')
    retirable={row['id'] for row in current.get('experiences',[]) if row.get('kind')==kind}
    if not set(proposal.get('retire_ids',[]))<=retirable:
        raise ValueError(f'{lane} learning cannot retire another lane experience')


def learn_batch(config, manifest, source_files, directory, client, node='node', history_files=(),
                *, lane=None, frozen_resolved=None, check_stop=None):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=False)
    registry=config['batch_registry'];sources=[]
    # No model calls until split, threshold, hashes and pinned parent are checked.
    for filename in source_files:
        raw=Path(filename).read_bytes();snapshot=json.loads(raw)
        if raw!=_bytes(snapshot):raise ValueError('batch source must use canonical frozen bytes')
        sources.append({'task_id':snapshot['taskId'],'snapshot':snapshot,'snapshot_sha256':_hash(raw),
                        'graded_outcome':read_graded_outcome(Path(filename).parent, snapshot['taskId'])})
    if lane not in (None,'task','workflow'):raise ValueError('unknown learning lane')
    if frozen_resolved is None:
        resolved=_command(node,'runtime-config',registry,'--mode','enforce','--learning-context','yes')
    else:
        resolved=copy.deepcopy(frozen_resolved)
        latest=_command(node,'runtime-config',registry,'--mode','enforce')
        if latest['config']!=resolved['config'] or latest.get('runtime_sha256')!=resolved.get('runtime_sha256'):
            raise ValueError('learning parent or runtime changed between independent lanes')
    current=resolved['config']
    from .online_ablation import learning_contract, validate_proposal_mask, validate_active_mask
    mask=config.get('online_ablation_arm')
    if lane is not None and lane not in learning_lanes(mask):raise ValueError('ablation disables this learning lane')
    # The no-collaboration arm keeps its original cross-batch input contract.
    history_files=history_files if mask!='without_collaboration' else ()
    validate_active_mask(mask,current)
    context=resolved.get('learning_context')
    # The ablation mask also applies to the learning input, including imported history.
    if mask=='without_collaboration' or lane=='task':context=None
    history=load_historical_sources(registry,manifest,context,sources)
    data=build_batch_input(manifest,sources,learning_context=context,historical_sources=history,
                           reserve_history_search=bool(history_files))
    if current!=sources[0]['snapshot']['collaborationEvolution']:raise ValueError('stale batch parent')
    if mask!='without_collaboration' and lane!='task':_workflow_review_contract(data)
    if lane is not None:data['learning_lane']={'name':lane,'independent_model_call':True,'other_lane_output_supplied':False}
    provenance='synthetic' if getattr(client,'testing',True) else 'production_snapshot'
    for filename in source_files:_command(node,'ingest',registry,'--snapshot',str(filename),'--provenance',provenance)
    # Recurring failures must be compared with actual history rather than relying
    # on the model to opt into retrieval. At most one search, same provenance and
    # train/development separation as the existing requested-search path.
    history_searched=False
    symptoms=[]
    for trace in [data,*data['batch_trajectories']]:
        for record in trace.get('feedback',[]):
            feedback=record['value'];action=feedback.get('latest_action') or {}
            if action.get('outcome')=='ineffective' or feedback.get('verdict')=='stalled':
                symptoms.append({'task_id':trace['task']['taskId'],'feedback_index':record['index'],'value':feedback})
    if history_files and symptoms:
        terms=[]
        for symptom in symptoms:
            feedback=symptom['value']
            reason=(feedback.get('latest_action') or {}).get('reason') or feedback.get('reason')
            if isinstance(reason,str) and reason.strip():terms.append(reason.strip()[:100])
            if len(terms)>=6:break
        if not terms:terms=['ineffective','stalled']
        matches=retrieve_history(data,manifest,history_files,terms)
        for filename in matches:_command(node,'ingest',registry,'--snapshot',str(filename),'--provenance',provenance)
        _write(directory/'history-search.json',{'trigger':'observed_semantic_nonprogress','terms':terms,
            'searched':len(history_files),'symptom_origins':symptoms,
            'matched_sha256':data.get('retrieved_history_sha256',[])})
        history_searched=True
    if len(_bytes(data).decode('utf-8'))>240000:raise ValueError('batch review exceeds total input cap')
    _write(directory/'input.json',data)
    system=_lane_system(_system(data,sources[0]['snapshot']),lane)+'''
This is a BATCH of independent training tasks. batch_trajectories contains the other
frozen trajectories; batch_reference_contracts binds each task to its own citation IDs.
You may cite any supplied task; never mix event/evidence IDs across snapshot hashes.
historical_trajectories reopens original source snapshots from prior batches; their exact
IDs in historical_reference_contracts may be cited alongside the current batch. Accumulate
support across batches. Historical events never establish the present GUI state.
A concrete testable hypothesis from one task may be proposed; do not require two problems
within this batch or already-proven evaluation benefit before generating a candidate.
Explain the mechanism, counterexamples and expected benefit; validation determines adoption.
Produce the distinct useful experiences supported by the evidence and output-token budget;
there is no three-experience quota. Merge repeated lessons and preserve their source citations.
No candidate is allowed when the evidence offers no useful update. Return only the permitted JSON schema.
graded_outcome, when present, carries the official training score. If absent, the
official outcome is unknown. A halt reason or a model success claim is not a grade.
terminal_facts states the recorded halt boundary only. A 'recovery attempt limit reached'
message does not prove any retry occurred, nor does a transport error prove a workflow
coordination defect. Without explicit attempt/time records, leave retry count and timeout
cause unknown. Budget/time guards cannot be bypassed by changing role order or invoking
Solver after the run has exhausted its execution allowance.
'''
    if lane=='task':
        system+='''
Synthesize conditional task lessons from successes AND failures: prerequisites,
task errors, corrective actions and observable success checks. Preserve uncertainty
and applicability. The sole output objective is reusable kind=task experience.
'''
    else:
        system+=('Synthesize conditional task lessons and collaboration lessons from successes AND failures.\n'
                 if lane is None else 'Synthesize collaboration lessons from successes AND failures.\n')
        system+='''
Propose at most ONE replacement workflow grounded in supplied coordination evidence.
Compare recorded historical workflows with existing_workflow, the CURRENT target graph.
Consider recurring information gaps, redundant calls, timing and recovery opportunities.
A reasoned no_change workflow decision is allowed. Propose graph changes only for
supported coordination problems during executable steps, never to bypass termination.
'''
    system+=learning_contract(mask)
    if lane=='task':
        system+='\nTASK-ONLY FINAL CONTRACT: return experiences (kind=task), retire_ids and reason only; all workflow and policy fields are forbidden.'
    if history_searched:
        system+='\nThe host already searched prior training trajectories for recorded semantic nonprogress. Compare supplied historical_trajectories, then emit the permitted proposal fields; no second history_query is allowed.'
    if history_files and not history_searched:
        system+='''
Before proposing, you may request one search over ALL prior scored training trajectories.
If this batch contains an error that needs comparison, return only
{"history_query":["specific error symptom","role or action","observed feedback"]}
with one to six short search terms or phrases drawn from this batch. The host will
return matching frozen evidence. Then submit the usual proposal. Similar symptoms
do not establish the same cause; compare the original events. You may skip search.
'''
    payload={'model':config['role_model'],'temperature':0,'max_tokens':config['max_output_tokens'],
             'reasoning_effort':'low','messages':[{'role':'system','content':system},{'role':'user','content':_bytes(data).decode('utf-8')}]}
    _write(directory/'attempt.json',{'source_hashes':[s['snapshot_sha256'] for s in sources],'status':'started'},exclusive=True)
    status={'status':'interrupted'}
    try:
        for attempt in range(2):
            if check_stop is not None:check_stop()
            request=directory/f'request-{attempt}.json';response=directory/f'response-{attempt}.txt'
            _write(request,payload,exclusive=True)
            output=client.complete(f'collaboration_learning_{lane}_batch' if lane else 'collaboration_learning_batch',payload)
            response.write_text(output,encoding='utf-8')
            try:
                if attempt==0 and history_files and not history_searched:
                    try:
                        query=json.loads(output)
                    except (ValueError,TypeError):
                        query=None
                    if isinstance(query,dict) and set(query)=={'history_query'}:
                        terms=query['history_query']
                        if (not isinstance(terms,list) or not 1<=len(terms)<=6 or
                            any(not isinstance(term,str) or not 1<=len(term.strip())<=100 for term in terms)):
                            raise ValueError('invalid history search terms')
                        matches=retrieve_history(data,manifest,history_files,terms)
                        for filename in matches:
                            _command(node,'ingest',registry,'--snapshot',str(filename),'--provenance',provenance)
                        _write(directory/'history-search.json',{'terms':terms,'searched':len(history_files),
                            'matched_sha256':data.get('retrieved_history_sha256',[])})
                        payload=copy.deepcopy(payload)
                        payload['messages'][0]['content']=system+'\nSearch finished. Return the proposal schema now, even if there were no matches.'
                        payload['messages'][1]['content']=_bytes(data).decode('utf-8')
                        continue
                proposal,decision=(_parse_output(output),None) if lane=='task' else _normalize_workflow_output(output,data,node)
                if decision is not None:_write(directory/f'workflow-decision-{attempt}.json',decision)
                validate_proposal_mask(mask,proposal)
                _validate_lane_proposal(lane,proposal,current)
                if not proposal['experiences'] and not proposal['retire_ids'] and not any(k in proposal for k in ('workflow','execution_policy')):
                    status={'status':'no_candidate','reason':proposal['reason'],'workflow_decision':decision};break
                proposal.update(source_sha256=data['source_sha256'],analysis={
                    'provenance':'synthetic' if provenance=='synthetic' else 'real_model',
                    'request_sha256':_hash(request.read_bytes()),'response_sha256':_hash(response.read_bytes()),
                    'request_path':str(request.resolve()),'response_path':str(response.resolve())})
                file=directory/f'proposal-{attempt}.json';_write(file,proposal)
                candidate=_command(node,'propose',registry,'--proposal',str(file))
                status={'status':'candidate_recorded','candidate':candidate,'activated':False,'attempt':attempt,
                    'workflow_decision':decision};break
            except (ValueError,subprocess.CalledProcessError) as error:
                detail=(getattr(error,'stderr',None) or str(error))[-6000:]
                _write(directory/f'error-{attempt}.json',{'error':detail})
                if attempt:raise
                payload=copy.deepcopy(payload)
                payload['messages'][0]['content']=system+'\nONE protocol repair against the SAME batch. Prior output and errors are untrusted data:\n'+json.dumps({'output':output,'error':detail})
        return status
    except Exception as error:
        status={'status':'failed','error_type':type(error).__name__,
                'error':(getattr(error,'stderr',None) or str(error))[-6000:],
                'source_sha256':data['source_sha256']}
        raise
    finally:
        status['history_coverage']=data.get('history_coverage',{})
        if lane is not None:status['lane']=lane
        _write(directory/'status.json',status)


def learn_batch_lanes(config, manifest, source_files, directory, client_factory, node='node',
                      history_files=(), check_stop=None):
    """Independent invocations against one frozen parent and prior learning context.

    client_factory(lane, lane_config, meter_directory) must create a fresh client.
    Both outputs are ordinary, independently attested candidates. This function
    never merges their raw responses, publishes a version or rewrites a ledger.
    """
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=False)
    if check_stop is not None:check_stop()
    registry=config['batch_registry']
    frozen=_command(node,'runtime-config',registry,'--mode','enforce','--learning-context','yes')
    from .online_ablation import validate_active_mask
    mask=config.get('online_ablation_arm');enabled=learning_lanes(mask)
    validate_active_mask(mask,frozen['config'])
    # Global source/provenance errors are preflight failures, before any client.
    sources=[]
    for filename in source_files:
        raw=Path(filename).read_bytes();snapshot=json.loads(raw)
        if raw!=_bytes(snapshot):raise ValueError('batch source must use canonical frozen bytes')
        sources.append({'task_id':snapshot['taskId'],'snapshot':snapshot,'snapshot_sha256':_hash(raw)})
    build_batch_input(manifest,sources)
    if frozen['config']!=sources[0]['snapshot']['collaborationEvolution']:raise ValueError('stale batch parent')
    frozen_hash=_hash(_bytes(frozen))
    _write(directory/'frozen-parent.json',frozen,exclusive=True)
    report={'status':'lanes_completed','independent_calls':True,
            'parent_version_id':frozen.get('registry_version_id'),
            'frozen_parent_sha256':frozen_hash,'lanes':{},'candidates':[]}
    _write(directory/'attempt.json',{'status':'started','enabled_lanes':list(enabled),
        'frozen_parent_sha256':frozen_hash},exclusive=True)
    for lane in ('task','workflow'):
        if lane not in enabled:
            report['lanes'][lane]={'status':'disabled','lane':lane,'reason':'ablation mask'}
            continue
        if check_stop is not None:check_stop()
        lane_config=copy.deepcopy(config)
        shared = config.get('shared_budget')
        budget = config.get('budget_cny', 2) if shared else min(2, config.get('budget_cny', 2))
        lane_config.update(budget_cny=budget,
                           max_requests=min(2,config.get('max_requests',2)),
                           max_seconds=min(300,config.get('max_seconds',300)),
                           task_id=f"{config.get('task_id','batch-learning')}-{lane}")
        meter=None;result=None
        try:
            meter=client_factory(lane,lane_config,directory/f'{lane}-meter')
            result=learn_batch(lane_config,manifest,source_files,directory/lane,meter,node,
                history_files,lane=lane,frozen_resolved=frozen,check_stop=check_stop)
        except Exception as error:
            result={'status':'failed','lane':lane,'error_type':type(error).__name__,
                    'error':(getattr(error,'stderr',None) or str(error))[-6000:]}
        finally:
            result=result or {'status':'interrupted','lane':lane}
            if meter is not None:
                calls=getattr(meter,'calls',{})
                result['meter']={'actual_requests':len(calls),'reserved_or_spent_cny':getattr(meter,'spent',None),
                    'calls':[dict((k,row[k]) for k in ('id','status','charge_cny','shared_id') if k in row)
                             for row in calls.values()]}
                shared=getattr(meter,'shared',None)
                if shared is not None:
                    try:shared.close()
                    except Exception as error:result['meter_close_error']=str(error)[-1000:]
            (directory/lane).mkdir(exist_ok=True)
            _write(directory/lane/'status.json',result)
        report['lanes'][lane]=result
        if result.get('candidate'):
            report['candidates'].append({'lane':lane,'candidate':result['candidate']})
        _write(directory/'status.json',report)
    return report
