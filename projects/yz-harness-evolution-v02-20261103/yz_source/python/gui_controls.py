"""A task-local metadata/history channel; never parses or executes GUI code."""
import json


class ControlYield(BaseException):
    """Escape the native parser's generic retry without inventing a GUI action."""
    def __init__(self, request=None, reason=None, recorded=False):
        self.request, self.reason, self.recorded = request, reason, recorded


def control_request(output):
    marker = 'KAM_CONTROL_JSON:'
    stripped = output.strip()
    if not stripped.startswith(marker):
        return None
    try:
        request = json.loads(stripped[len(marker):].strip())
    except (ValueError, TypeError) as exc:
        raise ValueError('Control envelope must contain only one JSON object, with no native code') from exc
    if not isinstance(request, dict) or request.get('action') not in ('history', 'update'):
        raise ValueError('Solver controls support history or update only')
    if len(stripped) > 22000:
        raise ValueError('Control envelope is too large')
    return request
