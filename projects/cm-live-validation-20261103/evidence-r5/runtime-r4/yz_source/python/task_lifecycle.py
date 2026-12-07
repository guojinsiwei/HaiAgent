"""Seal the solve boundary before learning and read costs after the agent closes."""


def seal_task(agent, reason):
    """No model or observation: safe to call before official grading/evidence capture."""
    result = {'task_end_reason': reason}
    try:
        finalizer = getattr(agent, 'finish_task', None)
        if callable(finalizer):
            finalizer(reason)
    except BaseException as error:
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        result['finalization_error'] = type(error).__name__
    return result


def finish_and_account(agent, reason, *, seal=True):
    solving_cost = agent.client.spent
    solving_calls = len(agent.client.calls)
    result = {'task_end_reason': reason, 'solving_accounted_cny': solving_cost,
              'solving_model_requests': solving_calls}
    try:
        if seal:
            result.update(seal_task(agent, reason))
    finally:
        try:
            agent.close()
        except BaseException as error:
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                raise
            result['close_error'] = type(error).__name__
    result.update(total_accounted_cny=agent.client.spent, model_requests=len(agent.client.calls),
                  collaboration_learning_cny=agent.client.spent - solving_cost,
                  collaboration_learning_requests=len(agent.client.calls) - solving_calls)
    return result
