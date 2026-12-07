"""Bounded coverage selection: native labels, fixed ordering, no paid outcomes."""
def select_cases(rows):
    usable=[row for row in rows if row['eligible']]
    selected=[]
    for kind in ('normal','failure'):
        group=[row for row in usable if row['case']['kind']==kind]
        changed=[row for row in group if row['input_changed']]
        unchanged=[row for row in group if not row['input_changed']]
        # Preserve an unchanged control when available and one exposed case.
        chosen=(changed[:1]+unchanged[:1]) if changed and unchanged else group[:2]
        selected.extend(row['case'] for row in chosen)
    kinds={row['kind'] for row in selected}
    selected_ids={row['case_id'] for row in selected}
    exposed=any(row['input_changed'] and row['case']['case_id'] in selected_ids for row in usable)
    return {'cases':selected,'normal_and_failure':kinds=={'normal','failure'},
            'candidate_exposed':exposed,'ready':kinds=={'normal','failure'} and exposed}
