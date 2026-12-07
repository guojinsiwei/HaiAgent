"""One metered model for every additive role; old decision harness is not loaded."""
import json
from pathlib import Path
import sys
from .config import validate_config
from .protocol import decode_object


def check_model(config, client):
    if getattr(client, 'live', False) and (
        getattr(client, 'model', None) != config['model']
        or getattr(client, 'reasoning_effort', None) != config['reasoning_effort']
    ):
        raise ValueError('live client model or reasoning effort differs from the experiment')


class MeteredModelClient:
    live=True
    def __init__(self, config, transport, directory):
        config=validate_config(config)
        if config.get('allow_live') is not True:
            raise ValueError('live model disabled; preparation does not authorize experiments')
        if not transport.get('shared_budget') or transport.get('budget_cny',0)<=0:
            raise ValueError('explicit shared ledger and positive budget required')
        if transport.get('monetary_limits_disabled'):
            raise ValueError('cumulative budget must be enforced')
        # Lazy import: offline preparation works on Windows without fcntl or a key.
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'yz_source'))
        from python.runtime import EmptyOutput, MeteredClient, OutputTruncated, RunStop
        self._run_stop = RunStop
        self._invalid_output = (EmptyOutput, OutputTruncated)
        self.model=config['model']
        self.reasoning_effort=config['reasoning_effort']
        cfg=dict(transport,allow_live=True,model=self.model,role_model=self.model,solver_model=self.model,
                 max_requests=config['limits']['max_requests'],max_seconds=config['limits']['max_seconds'])
        self.meter=MeteredClient(cfg,directory)

    def complete(self,role,messages):
        reasoning = ({'enable_thinking': False} if self.model == 'qwen3.7-flash'
                     else {'reasoning_effort': self.reasoning_effort})
        try:
            reply=self.meter.complete(role,{'model':self.model,'messages':messages,'temperature':0,
                **reasoning,'response_format':{'type':'json_object'}})
        except getattr(self, '_run_stop', ()) as error:
            if isinstance(error, self._invalid_output):
                raise ValueError('model returned incomplete JSON') from error
            raise RuntimeError(str(error)) from error
        # MeteredClient already validates the transport envelope and returns content.
        return decode_object(reply)

    @property
    def cost(self):
        return self.meter.spent

    @property
    def actual_requests(self):
        return len(self.meter.calls)

    def close(self):
        if self.meter.shared is not None:
            self.meter.shared.close()

