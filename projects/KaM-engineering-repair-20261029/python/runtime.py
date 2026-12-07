"""SUZ transport, complete role accounting, and isolated Node controller bridge."""
from __future__ import annotations
import json
import ast
import math
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import random
import urllib.error
import urllib.request
from urllib.parse import urlparse
from .shared_budget import SharedBudget

ROOT = Path(__file__).resolve().parents[1]


class RunStop(BaseException):
    """Escape the upstream agent's Exception retry loop without another paid call."""

class TransientTransport(RunStop):pass
class EmptyOutput(RunStop):pass


class ControllerBridge:
    def __init__(self, directory, task_id, instruction, config, node="node"):
        self.directory = Path(directory)
        self.process = subprocess.Popen([node, str(ROOT / "src" / "rpc.mjs")],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self.messages = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.rpc_timeout=config.get('controller_rpc_timeout',120)
        self.request_serial=0
        self.rpc_unavailable=False
        # Drain stderr to prevent child pipe backpressure; no model content is printed.
        self.error_reader = threading.Thread(target=lambda: self.process.stderr.read(), daemon=True)
        self.error_reader.start()
        self.call("init", directory=str(self.directory), config={
            "taskId": task_id, "instruction": instruction,
            "hldCritic": config.get("hld_critic",False),
            "plannerContract":config.get("planner_contract",False),
            "reliableEvidence":config.get("reliable_evidence",False),
            "semanticCompletionAudit":config.get('semantic_completion_audit',False),
            "activeVerification":config.get('active_verification',True),
            "adaptiveRecovery":config.get('adaptive_recovery',False),
            "routeFeedback":config.get('route_feedback',True),
            "monitorEvery": config.get("monitor_every", 2), "routeWindow": config.get("route_window", 8)})

    def _read(self):
        for line in self.process.stdout:
            self.messages.put(line)
        self.messages.put(None)

    def call(self, op, **kwargs):
        if getattr(self,'rpc_unavailable',False):raise RunStop('controller unavailable: previous RPC lost; never replay a mutating request')
        if op=='propose' and 'value' in kwargs:
            value=dict(kwargs['value'])
            # Retain original executed code in archives. Comments are subjective text.
            value['objectiveCommand']='\n'.join(a if a in ('WAIT','DONE','FAIL') else ast.unparse(ast.parse(a))
                for a in value.get('actions',[]))
            kwargs['value']=value
        if self.process.poll() is not None:
            raise RunStop('controller exited')
        try:
            self.request_serial=getattr(self,'request_serial',0)+1
            request_id=self.request_serial
            self.process.stdin.write(json.dumps({"op": op, "request_id":request_id, **kwargs}, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            line = self.messages.get(timeout=getattr(self,'rpc_timeout',120))
        except (OSError, queue.Empty) as exc:
            self.rpc_unavailable=True
            raise RunStop('controller unavailable: '+op+' '+type(exc).__name__+'; request not replayed') from exc
        if line is None:
            raise RunStop("controller exited")
        message = json.loads(line)
        if 'request_id' in message and message['request_id']!=request_id:
            self.rpc_unavailable=True
            raise RunStop('controller unavailable: mismatched RPC response; request not replayed')
        if not message["ok"]:
            if message.get('fatal'):
                raise RunStop('controller checkpoint unavailable: ' + message['error'])
            if message.get('terminal'):
                raise RunStop(message['error'])
            raise ValueError(message["error"])
        return message["result"]

    def close(self):
        if not self.process.stdin.closed:
            try:
                self.process.stdin.close()
            except OSError:
                pass
        if self.process.poll() is None:
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=5)
        self.reader.join(timeout=2)
        self.error_reader.join(timeout=2)
        self.process.stdout.close()
        self.process.stderr.close()


class MeteredClient:
    """One endpoint, all roles. Reserve the declared worst-case token cost first.

    Interrupted/unknown requests retain their reservation. Opt-in recovery admits
    at most two additional requests (one per failure category), subject to the same cumulative budget.
    Reopening a ledger reconstructs reservations before admitting calls.
    Prices are explicitly configured CNY per million tokens, with no assumed discount.
    """
    def __init__(self, config, directory, sender=None):
        self.config = config
        self.path = Path(directory) / "cost-ledger.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.calls = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                self.calls[event["id"]] = event
        self.sender = sender or self._send
        self.testing = sender is not None
        self.verified_models = set()
        self.shared = SharedBudget(config['shared_budget']) if config.get('shared_budget') else None
        for name in ("budget_cny", "input_cny_per_million", "output_cny_per_million"):
            value = config.get(name)
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError("Explicit nonnegative " + name + " required")
        for name in ("max_requests", "max_input_tokens", "max_output_tokens"):
            if not isinstance(config.get(name), int) or config[name] < 1:
                raise ValueError("Positive " + name + " required")
        self.max_seconds = config.get("max_seconds", 7200)
        if not isinstance(self.max_seconds, (int, float)) or not math.isfinite(self.max_seconds) or self.max_seconds <= 0:
            raise ValueError("Positive max_seconds required")
        self.start = time.monotonic()

    @property
    def spent(self):
        return sum(row["charge_cny"] for row in self.calls.values())

    def _record(self, event):
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        self.calls[event["id"]] = event

    def _send(self, payload):
        from .request_gate import request_slot,health
        with request_slot(self.config):
            try:
                response=self._network_send(payload)
            except BaseException as exc:
                health(self.config,False,type(exc).__name__)
                raise
            finish=(response.get('choices') or [{}])[0].get('finish_reason')
            health(self.config,finish not in {'network_error','upstream_error','error'},str(finish))
            return response

    def _network_send(self, payload):
        if self.config.get("allow_live") is not True:
            raise RunStop("live model calls disabled; configure an authorized endpoint and budget")
        base = self.config["base_url"].rstrip("/")
        parsed = urlparse(base)
        if parsed.username or parsed.password or parsed.query:
            raise RunStop("endpoint must not embed credentials")
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise RunStop("use HTTPS or a local SSH tunnel endpoint")
        from .provider_pause import current_key
        key = current_key(self.config)
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        request = urllib.request.Request(base + "/chat/completions",
            data=json.dumps({**payload, **({'stream':True,'stream_options':{'include_usage':True}} if self.config.get('stream_responses',False) else {})}).encode(), headers=headers, method="POST")
        try:
            if payload['model'] not in self.verified_models:
                # For the first version we require a vLLM-compatible server that exposes
                # its enforced context bound. The whole context bounds input tokens;
                # reserve output separately, conservatively, even though they overlap.
                metadata = urllib.request.Request(base + '/models', headers=headers)
                self._transport_event('metadata_start')
                with urllib.request.urlopen(metadata, timeout=20) as response:
                    models = json.load(response).get('data', [])
                model = next((m for m in models if m.get('id') == payload['model']), None)
                bound = model.get('max_model_len', model.get('contextLen')) if model else None
                contract = self.config.get('provider_contract', {})
                if bound is None and model is not None:
                    if (contract.get('model') == payload['model'] and
                        contract.get('base_url', '').rstrip('/') == base and
                        contract.get('source_url', '').startswith('https://')):
                        bound = contract.get('max_context_tokens')
                if not isinstance(bound, int) or not 0 < bound <= self.config['max_input_tokens']:
                    raise RunStop('endpoint context bound unavailable or too large; configure max_input_tokens >= server max_model_len')
                self.verified_models.add(payload['model'])
            self._transport_event('completion_start')
            if self.config.get('completion_transport') == 'curl_http2':
                from .curl_transport import open_completion
                body={**payload, **({'stream':True,'stream_options':{'include_usage':True}} if self.config.get('stream_responses',False) else {})}
                connection=open_completion(base+'/chat/completions',body,headers,
                    self.config.get('request_timeout',120),self._transport_event)
            else:
                connection=urllib.request.urlopen(request, timeout=self.config.get("request_timeout",120))
            with connection as response:
                if self.config.get('stream_responses',False) and 'text/event-stream' in response.headers.get('Content-Type',''):
                    from .streaming import read_completion
                    return read_completion(response, self.start+self.max_seconds)
                return json.load(response)
        except urllib.error.HTTPError as exc:
            body=exc.read().decode('utf-8',errors='replace')
            if key: body=body.replace(key,'[REDACTED]')
            # Diagnostic only; response bodies never include request headers or images.
            (self.path.parent/'transport-error.json').write_text(json.dumps({
                'status':exc.code,'message':body[:2000]},ensure_ascii=False),encoding='utf-8')
            try: detail=json.loads(body).get('error',{})
            except (ValueError,TypeError,AttributeError):detail={}
            if not isinstance(detail,dict):detail={'message':str(detail)}
            recovered_1210=(exc.code==400 and str(detail.get('code'))=='1210' and detail.get('type')=='upstream_error' and self.config.get('recover_upstream_1210',False))
            quota_rejected=any(str(detail.get(k,'')).lower() in {'insufficient_quota','insufficient_balance','quota_exceeded'} for k in ['code','type'])
            if (exc.code in {401,402,403} or quota_rejected) and self.config.get('provider_hold_file'):
                from .provider_pause import hold_and_wait
                hold_and_wait(self.config,exc.code)
                raise TransientTransport('provider account changed; retry same pending request within cumulative budget') from None
            error=TransientTransport if exc.code in {408,429,500,502,503,504} or recovered_1210 else RunStop
            raise error('model transport failed; charge remains reserved: HTTP '+str(exc.code)) from None
        except Exception as exc:
            self._transport_event('network_error',type(exc).__name__)
            from .streaming import StreamProviderError
            if isinstance(exc,StreamProviderError):
                detail=json.dumps(exc.detail,ensure_ascii=False)
                if key:detail=detail.replace(key,'[REDACTED]')
                (self.path.parent/'transport-error.json').write_text(json.dumps(dict(
                    status=200,category='stream_provider_error',message=detail[:2000],time=time.time())),encoding='utf-8')
                code=str(exc.detail.get('code',exc.detail.get('type',''))).lower()
                if code in {'insufficient_quota','insufficient_balance','quota_exceeded','invalid_api_key'} and self.config.get('provider_hold_file'):
                    from .provider_pause import hold_and_wait
                    hold_and_wait(self.config,402 if 'key' not in code else 401)
                    raise TransientTransport('provider account requires attention; pending request retained') from None
            # Do not log endpoint responses, auth headers, or keys.
            raise TransientTransport("model transport failed; charge remains reserved: " + type(exc).__name__) from None

    def _transport_event(self,phase,error=None):
        with (self.path.parent/'transport-events.jsonl').open('a') as f:
            f.write(json.dumps(dict(phase=phase,error_type=error,time=time.time(),call_id=len(self.calls)))+'\n')

    def complete(self, role, payload):
        payload = dict(payload)
        payload.setdefault('max_tokens', self.config.get('initial_output_tokens', self.config['max_output_tokens']))
        # One output recovery and one transport recovery, at most three requests.
        # Each reserves the same cumulative budget; no GUI action is replayed.
        recovered=set();transport_recovered=0
        transport_limit=self.config.get('transport_recoveries',1)
        if not isinstance(transport_limit,int) or not 0<=transport_limit<=4:raise ValueError('Invalid transport recovery configuration')
        maximum=2+transport_limit
        for attempt in range(maximum):
            try:
                return self._complete_once(role, payload)
            except (OutputTruncated,EmptyOutput,TransientTransport) as exc:
                enabled=isinstance(exc,OutputTruncated) or self.config.get('bounded_response_recovery',False)
                category='transport' if isinstance(exc,TransientTransport) else 'output'
                exhausted=transport_recovered>=transport_limit if category=='transport' else category in recovered
                if attempt==maximum-1 or exhausted or not enabled:raise RunStop(str(exc)+'; bounded recovery exhausted or disabled') from None
                recovered.add(category)
                if category=='transport':transport_recovered+=1
                if isinstance(exc,OutputTruncated):
                    recovery=self.config.get('truncation_recovery_tokens',0)
                    if not (payload['max_tokens']<recovery<=self.config['max_output_tokens'] or self.config.get('bounded_response_recovery',False) and recovery==payload['max_tokens']==self.config['max_output_tokens']):
                        raise RunStop('incomplete model output; no recovery allowance') from None
                    payload['max_tokens']=recovery
                if isinstance(exc,(OutputTruncated,EmptyOutput)):
                    # GLM-5.3 cannot disable thinking. A bounded recovery can
                    # lower effort instead of spending its whole output on it.
                    effort=self.config.get('output_recovery_reasoning_effort')
                    if effort is not None:
                        if effort not in {'low','high','max'}:
                            raise RunStop('invalid output recovery reasoning effort') from None
                        payload['reasoning_effort']=effort
                    payload['messages']=[*payload.get('messages',[]),{'role':'user','content':
                      'The previous request returned no usable final answer and NO action was executed. '
                      'Return a concise complete final answer in the required schema in content. '
                      'One GUI action block for Solver; one JSON object for roles. Do not narrate prior turns.'}]
                with (self.path.parent/'recovery-events.jsonl').open('a',encoding='utf-8') as stream:
                    stream.write(json.dumps({'role':role,'reason':type(exc).__name__,'prior_charge_retained':True,'attempt':attempt+1,
                        'reasoning_effort':payload.get('reasoning_effort'),'max_tokens':payload['max_tokens']})+'\n')
                if not self.testing:
                    delay=min(60,self.config.get('transport_backoff_seconds',2)*2**max(0,transport_recovered-1)) if category=='transport' else 2
                    time.sleep(delay+(random.random() if category=='transport' else 0))

    def _complete_once(self, role, payload):
        cfg = self.config
        from .provider_pause import wait_while_held
        wait_while_held(cfg)
        if not self.testing and cfg.get('allow_live') is True:
            from .provider_pause import current_key
            try: current_key(cfg)
            except OSError as exc: raise RunStop('local credential unavailable before reservation: '+type(exc).__name__) from None
        with self.lock:
            if time.monotonic() - self.start >= self.max_seconds:
                raise RunStop("wall-time limit reached")
            if len(self.calls) >= cfg["max_requests"]:
                raise RunStop("all-role model request limit reached")
            if not self.testing and cfg.get("allow_live") is not True:
                raise RunStop("live model calls disabled")
            tokens = payload.get("max_tokens", cfg["max_output_tokens"])
            if not isinstance(tokens, int) or not 0 < tokens <= cfg["max_output_tokens"]:
                raise RunStop("output cap exceeds configured limit")
            billing_tokens=cfg.get('max_billable_output_tokens',tokens)
            if not isinstance(billing_tokens,int) or isinstance(billing_tokens,bool) or billing_tokens<tokens:
                raise RunStop('invalid billable output reservation bound')
            reserve = (cfg["max_input_tokens"] * cfg["input_cny_per_million"] +
                       billing_tokens * cfg["output_cny_per_million"]) / 1_000_000
            if cfg["budget_cny"] <= 0 or self.spent + reserve > cfg["budget_cny"] + 1e-12:
                raise RunStop("all-role budget cannot reserve next request")
            shared_id = None
            if self.shared:
                try:
                    shared_id = self.shared.reserve(role, reserve)
                except ValueError as exc:
                    raise RunStop(str(exc)) from None
            call_id = len(self.calls) + 1
            event = {"id": call_id, "role": role, "status": "reserved", "charge_cny": reserve,
                     "reserved_cny": reserve, "timestamp": time.time(), "shared_id": shared_id,
                     "requested_output_tokens":tokens,"reserved_output_tokens":billing_tokens}
            self._record(event)
        started = time.monotonic()
        response = self.sender(payload)  # Unknown charges remain reserved during bounded recovery.
        usage = response.get("usage", {})
        pi, co = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in (pi, co)):
            raise RunStop("missing complete token usage; reservation retained")
        charge = (pi * cfg["input_cny_per_million"] + co * cfg["output_cny_per_million"]) / 1_000_000
        row = {**event, "status": "settled", "charge_cny": charge, "usage": usage,
               "elapsed_seconds": time.monotonic()-started}
        with self.lock:
            if self.shared:
                self.shared.settle(shared_id, charge)
            self._record(row)
        if pi > cfg["max_input_tokens"] or co > billing_tokens:
            raise RunStop("provider exceeded configured token bound; stop and reconcile pricing/caps")
        if co>tokens:self._transport_event('usage_above_requested_output_within_paid_reservation',str(co))
        choices = response.get("choices", [])
        with (self.path.parent/'model-responses.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps({'id':call_id,'role':role,'max_tokens':tokens,'reasoning_effort':payload.get('reasoning_effort'),'choices':choices},ensure_ascii=False)+'\n')
        if choices and choices[0].get('finish_reason') == 'length':
            raise OutputTruncated('output truncated')
        if choices and choices[0].get('finish_reason') in {'network_error','upstream_error','error'}:
            raise TransientTransport('provider reported network failure after usage settlement; no GUI action executed')
        if not choices or choices[0].get("finish_reason") != "stop":
            raise RunStop("incomplete model output; cost recorded, no automatic retry")
        content = choices[0].get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise EmptyOutput("empty model output; cost recorded")
        return content


class OutputTruncated(RunStop):
    pass


def parse_json(text):
    stripped = text.strip()
    if stripped.startswith("```json") and stripped.endswith("```"):
        stripped = stripped[7:-3].strip()
    elif stripped.startswith("```") and stripped.endswith("```"):
        stripped = stripped[3:-3].strip()
    obj = json.loads(stripped)
    if not isinstance(obj, dict):
        raise ValueError("role response must be a JSON object")
    return obj
