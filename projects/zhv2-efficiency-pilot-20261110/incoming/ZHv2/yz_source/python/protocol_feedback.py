"""Describe supplied reference namespaces without inventing or repairing evidence."""
import json


def critic_reference_feedback(stage, context, output, error):
    """Describe exact existing check/reference constraints; never project a verdict."""
    p=context['payload'];current=p['frame_id'];evidence=p.get('evidence',{})
    frame_ids=[f['id'] for f in (p.get('visual') or {}).get('frames',[]) if isinstance(f,dict) and 'id' in f]
    if current not in frame_ids:frame_ids.append(current)
    checks=(p.get('verification') or {}).get('checks',[])
    by_check={c['id']:c for c in checks if isinstance(c,dict) and 'id' in c}
    catalogue=[{'check_id':c['id'],'goal_ids':c.get('goal_ids',[]),
                'allowed_supplied_evidence_ids':[e for e in c.get('evidence_ids',[]) if e in evidence]}
               for c in by_check.values()]
    bindings={eid:{'frame_ids':[f for f in row.get('frame_ids',[row.get('before'),row.get('after')]) if f in frame_ids]}
              for eid,row in evidence.items()}
    for transient in p.get('transient_keyframes',[]):
        eid=transient.get('evidence_id');fid=transient.get('id')
        if eid in bindings and fid in frame_ids and fid not in bindings[eid]['frame_ids']:
            bindings[eid]['frame_ids'].append(fid)
    try:
        raw=output.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
        value=json.loads(raw)
    except (ValueError,AttributeError):value={}
    if not isinstance(value,dict):value={}
    diagnostics=[]
    if stage=='verdict':
        audit=value.get('task_audit') or {}
        if not isinstance(audit,dict) or not isinstance(audit.get('frame_ids'),list) or current not in audit['frame_ids']:
            diagnostics.append({'field':'task_audit.frame_ids','required_current_frame':current})
    for i,a in enumerate(value.get('assessments',[]) if isinstance(value.get('assessments'),list) else []):
        if not isinstance(a,dict) or a.get('status')!='met' or a.get('id')=='G0' and a.get('basis')=='goal_coverage':continue
        ids=a.get('check_ids',[]);ids=ids if isinstance(ids,list) else []
        eligible=[by_check[k] for k in ids if isinstance(k,str) and k in by_check and a.get('id') in by_check[k].get('goal_ids',[])]
        allowed=list(dict.fromkeys(e for c in eligible for e in c.get('evidence_ids',[]) if e in evidence))
        proposed=a.get('evidence_ids',[]);proposed=proposed if isinstance(proposed,list) else []
        invalid=[e for e in proposed if e not in allowed]
        if invalid or not proposed or len(eligible)!=len(ids) or not ids:
            diagnostics.append({'field':f'assessments[{i}].evidence_ids','goal_id':a.get('id'),
                'check_ids':ids,'invalid_evidence_ids':invalid,'allowed_supplied_evidence_ids':allowed,
                'rule':'Each named check must cover this goal; cite supporting evidence belonging to those checks.'})
    reliable='evidence_rules' in p or 'proposed_answer' in p or 'evidence_catalog' in p
    basis=('For final-state visible_result use supplied fresh linked screenshots according to evidence_rules. '
           'For answer basis the obligation must have evidence_type=answer; inspect its actual source '
           'screenshots and cite answer_revision='+str(p.get('answer_revision'))+'. For historical_event '
           'basis the obligation must explicitly have temporal_scope=historical_event and the screenshot '
           'must be linked to its executed observation. For G0 use goal_coverage only after all other '
           'goals are met and the independent task audit is supported.' if reliable else
           'For a final-state met assessment use basis=visible_result with the current supplied frame. '
           'Historical-event evidence must obey the original goal temporal_scope and supplied linkage.')
    return ('Repair only the invalid JSON/evidence fields against the SAME raw observations. '
            'Validation error: '+str(error)+'. CURRENT screenshot is '+current+'. '
            'For stage=verdict, task_audit.frame_ids must include the inspected current screenshot '
            'to anchor the current state. It is distinct from each assessment.frame_ids: eligible '
            'historical screenshots may prove an answer or historical event; do not rewrite them '
            'all as current visible_result. A current-frame citation is not proof of a historical fact. '+basis+
            ' Exact supplied check/reference catalogue: '+json.dumps({'diagnostics':diagnostics,
              'checks':catalogue,'evidence_to_frames':bindings,'supplied_frame_ids':frame_ids},ensure_ascii=False)+
            '. Do not expand a check, invent or relabel E/F/T/K IDs, append unrelated evidence, or '
            'change a conclusion just to pass validation. If supporting evidence is missing, keep '
            'status=unknown and a specific next_step. Never repeat GUI writes for protocol repair.')


def reference_feedback(payload, output):
    evidence=list(payload.get('evidence',{}))
    visual=payload.get('visual') or {}
    frames=[f['id'] for f in visual.get('frames',[]) if isinstance(f,dict) and 'id' in f]
    memory=[m['id'] for m in payload.get('memory',[]) if isinstance(m,dict) and 'id' in m]
    citations=[]
    try:
        raw=output.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
        value=json.loads(raw)
    except (ValueError,AttributeError):value=None

    def walk(value,path='$'):
        if len(citations)>=24:return
        if isinstance(value,dict):
            for key,item in value.items():
                child=path+'.'+key
                if key in ('evidence_ids','frame_ids'):
                    citations.append({'field':child,'received':item})
                else:walk(item,child)
        elif isinstance(value,list):
            for index,item in enumerate(value):walk(item,f'{path}[{index}]')
    walk(value)
    return (' Reference catalogue (field-specific validator constraints still apply): '+
            json.dumps({'supplied_transition_ids':evidence,'supplied_frame_ids':frames,
                        'supplied_memory_ids':memory,'proposed_reference_fields':citations},ensure_ascii=False)+
            '. Repair the specific rejected field. A supplied screenshot is not an executed '
            'transition; an archived ID is not supplied merely because it exists. Do not '
            'fabricate replacements, add unrelated evidence, or change factual conclusions '
            'to make validation pass.')
