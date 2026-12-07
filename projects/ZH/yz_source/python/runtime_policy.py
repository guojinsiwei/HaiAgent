"""Operational waits are independent of scientific and monetary task budgets."""
import math

WAIT_FLOORS = {
    'request_timeout': 7200,
    'connect_timeout': 120,
    'first_response_timeout': 1800,
    'stream_idle_timeout': 600,
    'metadata_timeout': 120,
    'controller_startup_timeout': 180,
    'controller_rpc_timeout': 180,
}


def seconds(config, name):
    value = config.get(name, WAIT_FLOORS[name])
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError('Positive finite timeout required: ' + name)
    return value


def generous_waits(config):
    result = dict(config)
    for key, floor in WAIT_FLOORS.items():
        result[key] = max(seconds(config, key), floor)
    # HTTP liveness is independent of the unlimited experiment duration.
    for key,bound in [('connect_timeout',30),('first_response_timeout',300),('stream_idle_timeout',180)]:
        result[key]=min(seconds(config,key),bound)
    result['transport_recoveries'] = max(config.get('transport_recoveries', 1), 3)
    result['bounded_response_recovery'] = True
    result['transport_backoff_seconds'] = max(config.get('transport_backoff_seconds', 2), 10)
    return result


def stability_profile(config):
    result=generous_waits(config)
    if {config.get('solver_model'),config.get('role_model')}=={'glm-5.3-flash'}:
        # Model-wide bound documented by the author. Do not infer that the
        # intermediary enforces the request's lower max_tokens; observed usage
        # already contradicts that assumption. Reserve the full advertised cap.
        result.update(max_output_tokens=131072,max_billable_output_tokens=131072,
                      initial_output_tokens=65536,role_max_tokens=32768,
                      truncation_recovery_tokens=131072,
                      billing_bound_source='https://docs.z.ai/guides/vlm/glm-5.3-flash',
                      billing_bound_basis='advertised_model_maximum; intermediary enforcement unverified')
    sync=dict(result.get('gui_sync',{}))
    sync['max_wait']=max(sync.get('max_wait',12),60)
    ocr=dict(sync.get('ocr',{}));ocr['timeout_seconds']=max(ocr.get('timeout_seconds',3),15)
    sync['ocr']=ocr;result['gui_sync']=sync
    return result
