"""Candidate-owned preferences compiled into runtime-owned role instructions."""


STRATEGY_OPTIONS = {
    'converter': {
        'organization': {
            'task_order': 'List all original obligations in the order requested.',
            'target_grouped': 'Group original obligations by target while preserving every requirement.',
        },
    },
    'planner': {
        'horizon': {
            'next_checkpoint': 'Detail the next unresolved checkpoint and keep the remaining route brief.',
            'whole_task': 'Plan the remaining route across all unresolved checkpoints.',
        },
        'navigation': {
            'visible_controls': 'Prefer visible controls when choosing a GUI route.',
            'keyboard_navigation': 'Prefer application keyboard navigation where its effect is known.',
        },
        'recovery': {
            'reinspect_context': 'Reinspect the current application and target before revising a failed route.',
            'alternative_route': 'Choose a different GUI route after reviewing the recorded failure.',
        },
    },
    'solver': {
        'granularity': {
            'one_observable_change': 'Choose an action that produces one observable change before continuing.',
            'finish_checkpoint': 'Keep the next unresolved checkpoint in focus when choosing each action.',
        },
        'navigation': {
            'visible_controls': 'Prefer visible controls for the next GUI action.',
            'keyboard_navigation': 'Prefer known application keyboard navigation for the next GUI action.',
        },
    },
    'monitor': {
        'evidence': {
            'delta_first': 'Inspect the latest visible change before checking it against existing goals.',
            'checkpoint_first': 'Inspect existing goals before checking the latest visible change.',
        },
    },
    'critic': {
        'inspection': {
            'current_first': 'Inspect current-state evidence before retrieving useful milestone evidence.',
            'milestone_first': 'Inspect useful milestone evidence and then verify the current state.',
        },
    },
}


def validate_strategies(value):
    if not isinstance(value, dict) or set(value) - set(STRATEGY_OPTIONS):
        raise ValueError('strategies must map known roles to structured preferences')
    for role, profile in value.items():
        if not isinstance(profile, dict) or set(profile) - set(STRATEGY_OPTIONS[role]):
            raise ValueError(f'{role} strategy requires known preference fields; free text is unsupported')
        for field, option in profile.items():
            if not isinstance(option, str) or option not in STRATEGY_OPTIONS[role][field]:
                raise ValueError(f'unsupported {role}.{field} strategy option')


def compile_strategy(role, profile):
    """No candidate text is interpolated into system instructions."""
    if role not in STRATEGY_OPTIONS and profile == {}:
        return ''
    validate_strategies({role: profile})
    return ' '.join(STRATEGY_OPTIONS[role][field][profile[field]] for field in sorted(profile))


def strategy_schema():
    return {role: {field: sorted(options) for field, options in fields.items()}
            for role, fields in STRATEGY_OPTIONS.items()}
