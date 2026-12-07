"""Hard experimental masks for independent, sequential online learners."""
ARMS=('full','without_local','without_task','without_collaboration')


def _check(arm):
    if arm is not None and arm not in ARMS:
        raise ValueError('unknown online ablation arm')


def learning_contract(arm):
    _check(arm)
    if arm=='without_task':
        return '\nEXPERIMENT MASK: Only kind=collaboration experiences are allowed. Do not propose task lessons. Workflow and execution_policy proposals remain allowed.\n'
    if arm=='without_collaboration':
        return '\nEXPERIMENT MASK: Only kind=task experiences are allowed. Omit workflow and execution_policy entirely. Do not propose collaboration experiences. The initial workflow is fixed.\n'
    return ''


def validate_proposal_mask(arm,proposal):
    _check(arm)
    if arm is None:return
    allowed={'task','collaboration'}
    if arm=='without_task':allowed={'collaboration'}
    if arm=='without_collaboration':
        allowed={'task'}
        if any(k in proposal for k in ('workflow','execution_policy')):
            raise ValueError('ablation prohibits workflow/execution_policy updates')
    if any(row.get('kind') not in allowed for row in proposal.get('experiences',[])):
        raise ValueError('ablation prohibits this experience kind (including unclassified lessons)')


def validate_active_mask(arm,config,initial=None):
    _check(arm)
    if arm is None:return
    validate_proposal_mask(arm,{'experiences':config.get('experiences',[])})
    if arm=='without_collaboration':
        if 'execution_policy' in config:
            raise ValueError('fixed-workflow arm contains an execution policy')
        if initial is not None and config.get('workflow')!=initial.get('workflow'):
            raise ValueError('fixed-workflow arm changed its initial graph')
