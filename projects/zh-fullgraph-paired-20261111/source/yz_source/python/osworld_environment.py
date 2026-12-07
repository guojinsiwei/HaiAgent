"""Thin checks around official DesktopEnv; no substitute actions or action replay."""
import io


class OSWorldInfrastructureError(RuntimeError):
    pass


def checked_observation(observation):
    from PIL import Image
    if not isinstance(observation, dict) or not isinstance(observation.get('screenshot'), bytes):
        raise OSWorldInfrastructureError('OSWorld screenshot response is missing')
    try:
        with Image.open(io.BytesIO(observation['screenshot'])) as image:
            if image.format != 'PNG' or min(image.size) <= 0:
                raise ValueError('invalid desktop PNG')
            image.verify()
    except Exception as error:
        raise OSWorldInfrastructureError('OSWorld screenshot response is not a complete PNG') from error
    return observation


class OfficialDesktopAdapter:
    """Delegate setup, execution and grading to the pinned official environment.

    DesktopEnv.step ignores execute_python_command's return value. Capture it
    here so a missing acknowledgement cannot masquerade as a completed action.
    The official controller owns its pre-send retry and input-release behavior.
    This adapter never retries a submitted GUI action.
    """
    def __init__(self, desktop):
        self.wrapped = desktop

    def __getattr__(self, name):
        return getattr(self.wrapped, name)

    def reset(self, **kwargs):
        return checked_observation(self.wrapped.reset(**kwargs))

    def step(self, action, **kwargs):
        terminal = action in ('WAIT', 'DONE', 'FAIL') if isinstance(action, str) else False
        if terminal:
            result = self.wrapped.step(action, **kwargs)
        else:
            controller = self.wrapped.controller
            original = controller.execute_python_command
            acknowledgements = []
            def checked(command):
                reply = original(command)
                if not isinstance(reply, dict) or type(reply.get('returncode')) is not int:
                    raise OSWorldInfrastructureError('GUI execution acknowledgement missing; action may have executed; no replay')
                if reply.get('status') not in (None, 'success') or reply['returncode'] != 0:
                    raise OSWorldInfrastructureError('Guest GUI command failed: '+str(reply.get('error', ''))[:300])
                acknowledgements.append(reply)
                return reply
            controller.execute_python_command = checked
            try:
                result = self.wrapped.step(action, **kwargs)
                if not acknowledgements:
                    raise OSWorldInfrastructureError('Official action controller did not acknowledge execution')
            finally:
                controller.execute_python_command = original
        if not isinstance(result, (tuple, list)) or len(result) != 4:
            raise OSWorldInfrastructureError('OSWorld returned an invalid step envelope')
        checked_observation(result[0])
        return result
