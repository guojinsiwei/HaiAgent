"""Typed, evolvable role preferences compiled into fixed protocol-safe guidance."""

# Candidates select behavior; they cannot supply instructions that redefine a role.
STRATEGY_OPTIONS = {
    'converter': {'organization': {
        'task_order': 'List the original obligations in the order requested.',
        'target_grouped': 'Group original obligations by their requested target, preserving every obligation.',
    }},
    'planner': {
        'horizon': {
            'next_checkpoint': 'Detail the next unresolved checkpoint and retain a brief outline of the remaining requirements.',
            'whole_task': 'Outline the full route across all unresolved checkpoints before detailing the next action.',
        },
        'navigation': {
            'visible_controls': 'Prefer visible application controls for navigation when available.',
            'keyboard_navigation': 'Prefer known application keyboard shortcuts when their effect can be checked visibly.',
        },
        'recovery': {
            'reinspect_context': 'On a failed route, inspect the active application, selection and dialog before revising the route.',
            'alternative_route': 'On a failed route, seek a different visible GUI route to the same original requirement.',
        },
    },
    'solver': {
        'granularity': {
            'one_observable_change': 'Choose the next action to produce one readily observable change, then inspect the result.',
            'finish_checkpoint': 'Keep the next action focused on the current unresolved checkpoint until its visible evidence is obtained.',
        },
        'navigation': {
            'visible_controls': 'Prefer a visible application control when choosing the next GUI action.',
            'keyboard_navigation': 'Prefer a known application keyboard shortcut when its effect can be checked visibly.',
        },
    },
    'monitor': {'evidence': {
        'delta_first': 'Examine the latest action and visual change before checking every supplied checkpoint.',
        'checkpoint_first': 'Examine the supplied checkpoints before relating their evidence to the latest action.',
    }},
    'critic': {'inspection': {
        'current_first': 'Start evidence review with the current screen; inspect archived evidence when needed for any criterion.',
        'milestone_first': 'Start by identifying relevant milestone frames; inspect them when needed and check the current screen for contradictions.',
    }},
}


def validate_strategies(value):
    if not isinstance(value, dict) or set(value) - STRATEGY_OPTIONS.keys():
        raise ValueError('strategies require known role profiles')
    for role, profile in value.items():
        options = STRATEGY_OPTIONS[role]
        if not isinstance(profile, dict) or set(profile) - options.keys():
            raise ValueError(f'{role} strategy requires typed preference fields')
        for field, choice in profile.items():
            if not isinstance(choice, str) or choice not in options[field]:
                raise ValueError(f'unsupported {role} strategy option: {field}')


def compile_strategy(role, profile):
    if profile == {} and role not in STRATEGY_OPTIONS:
        return ''
    validate_strategies({role: profile})
    return ' '.join(STRATEGY_OPTIONS[role][field][profile[field]] for field in sorted(profile))


def strategy_schema():
    return {role: {field: list(choices) for field, choices in fields.items()}
            for role, fields in STRATEGY_OPTIONS.items()}
