"""State feasibility screen for NEW proposals; no models, scores, or GUI.

This over-approximates native scheduling and role outcomes. It rejects proven
missing producers / dead completion paths, not uncertain task-quality changes.
Historical versions stay readable and retain their original identities.
"""
from collections import deque

def check_graph_admission(graph):
    nodes={n['id']:n for n in graph['nodes']}
    # contract, draft, route, monitor-feedback, observed, captured, phase, audit
    start=(False,False,False,False,False,False,'idle',False)
    queue=deque([(graph['entry'],start)]);seen=set();roles=set();terminals=set()
    def put(dest,state):queue.append((dest,tuple(state)))
    while queue:
        at,state=queue.popleft()
        if (at,state) in seen:continue
        seen.add((at,state));n=nodes[at];kind=n['type'];c,d,r,m,o,cap,phase,audit=state
        if kind=='end':continue
        if kind=='branch':
            q=n['condition']['kind']
            known={'always':True,'contract_needed':not c,'planner_contract':True,'hld_critic':True,
                'verification_active':phase in ('verifying','review_ready'),
                'verification_ready':phase=='review_ready','verification_complete':phase=='verified',
                'check_ready':phase=='verifying','has_verification_evidence':o,
                'audit_supported':audit,'monitor_stalled':m and r,'monitor_latest_ineffective':m and r}
            for choice in ([known[q]] if q in known else [True,False]):put(n['on_true' if choice else 'on_false'],state)
        elif kind=='role':
            role,stage=n['role'],n.get('stage');allowed=True;v=list(state)
            if role=='planner' and stage=='contract':v[1]=True
            elif role=='planner':allowed=c and phase not in ('verifying','review_ready');v[2]=True
            elif role=='monitor':allowed=o;v[3]=True
            elif role=='critic':
                allowed=c or stage=='plan'
                if stage=='plan':v[0]=True
                elif stage=='verify':allowed=allowed and cap;v[6]='verifying'
                elif stage=='check':allowed=allowed and phase=='verifying';v[6]='review_ready'
                elif stage=='verdict':allowed=allowed and phase in ('verifying','review_ready');v[6]='verified'
                elif stage=='audit':v[7]=True
                elif stage=='review':allowed=allowed and phase=='review_ready';v[6]='verified'
            if allowed:roles.add((role,stage));put(n['on_success'],v)
            put(n['on_failure'],state)
        elif kind=='review_contract':
            if d:v=list(state);v[0]=True;put(n['on_success'],v)
            put(n['on_failure'],state)
        elif kind=='solver':
            put(n['on_action'],state);put(n['on_done'],state);put(n['on_error'],state)
        elif kind=='capture_completion':
            v=list(state);v[5]=True;put(n['on_success'],v);put(n['on_failure'],state)
        elif kind=='dispatch':put(n['on_success'],state);put(n['on_failure'],state)
        elif kind=='yield':
            v=list(state);v[3]=False;v[4]=True;put(n['next'],v)
        elif kind=='recover':
            v=list(state)
            if n['kind']=='verification_protocol':v[6]='idle';v[7]=False
            put(n['next'],v)
        elif kind=='retrieve_evidence':put(n['next'],state)
        elif kind=='finalize':
            if cap and (n['mode']=='solver_success' or phase=='verified'):
                terminals.add(n['id']);put(n['on_success'],state)
            put(n['on_failure'],state)
    errors=[]
    if not terminals:errors.append('no state-feasible completion path from a fresh task')
    if any(n.get('role')=='monitor' for n in nodes.values()) and ('monitor',None) not in roles:
        errors.append('Monitor has no first-call path; monitor-derived conditions cannot bootstrap it')
    if any(n.get('role')=='critic' and n.get('stage')!='plan' for n in nodes.values()) and not any(r=='critic' and s!='plan' for r,s in roles):
        errors.append('Critic cannot run: establish contract and verification prerequisites first')
    if errors:raise ValueError('Graph admission: '+'; '.join(errors))
    return {'status':'passed','scope':'state_feasibility_only','quality_gain_proven':False,
            'states_checked':len(seen),'feasible_roles':[list(x) for x in sorted(roles,key=str)],'completion_nodes':sorted(terminals)}
