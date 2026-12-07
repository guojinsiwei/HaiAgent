"""Describe supplied reference namespaces without inventing or repairing evidence."""
import json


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
