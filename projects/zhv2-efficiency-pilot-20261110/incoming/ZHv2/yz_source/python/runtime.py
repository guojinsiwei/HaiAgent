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
from contextlib import contextmanager
import time
import random
import re
import uuid
import urllib.error
import urllib.request
from urllib.parse import urlparse
from .shared_budget import SharedBudget
from .route_actions import action_operations
from .runtime_policy import seconds

ROOT = Path(__file__).resolve().parents[1]

def native_proposal(value, structured_operations=False):
    """Same non-executing action parser for live and frozen controllers."""
    value=dict(value)
    value['objectiveCommand']='\n'.join(a if a in ('WAIT','DONE','FAIL') else ast.unparse(ast.parse(a))
        for a in value.get('actions',[]))
    if structured_operations:value['actionOperations']=action_operations(value.get('actions',[]))
    return value


class RunStop(BaseException):
    """Escape the upstream agent's Exception retry loop without another paid call."""

class TransientTransport(RunStop):
    def __init__(self, message, acceptance='unknown'):
        self.acceptance=acceptance
        super().__init__(message)
class EmptyOutput(RunStop):pass


class ControllerBridge:
    def __init__(self, directory, task_id, instruction, config, node="node"):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True)
        self.task_id=task_id
        self.rpc_timeout=seconds(config,'controller_rpc_timeout')
        self.startup_timeout=seconds(config,'controller_startup_timeout')
        self.request_serial=0;self.poisoned=False;self.strict_ids=True
        self.stderr_summary=[]
        self.route_execution = config.get('route_execution', False)
        self.hld_controls = config.get('hld_controls', False)
        # Only restart the stateless readiness phase. Never replay init or an
        # uncertain state-changing RPC, and never replay a GUI action.
        from .request_gate import controller_slot
        with controller_slot(config):
            for attempt in range(2):
                self._spawn(node)
                try:
                    ready=self.call('ping')
                    if ready.get('protocol')!=2:raise RunStop('controller protocol mismatch')
                    break
                except RunStop:
                    self.close()
                    if attempt:raise
                    self.poisoned=False
            try:self._initialize(task_id,instruction,config)
            except BaseException:
                self.close()
                raise

    def _spawn(self,node):
        self.process = subprocess.Popen([node, str(ROOT / "src" / "rpc.mjs")],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
        self.messages = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        # Drain stderr to prevent child pipe backpressure; no model content is printed.
        self.error_reader = threading.Thread(target=self._read_errors, daemon=True)
        self.error_reader.start()

    def _read_errors(self):
        for line in self.process.stderr:
            # Store structural diagnostics only; arbitrary exception messages
            # can quote model contents. Paths and bodies do not enter this log.
            codes=re.findall(r'\b(?:EACCES|EPERM|ENOENT|ENOSPC|ENOMEM|EBUSY|ERR_[A-Z_]+|SyntaxError|TypeError|RangeError)\b',line)
            if codes:self.stderr_summary=(self.stderr_summary+codes)[-20:]

    def _diagnostic(self,category,op,request_id,started,**extra):
        if not hasattr(self,'directory'):return
        value=dict(category=category,task_id=self.task_id,op=op,request_id=request_id,
                   elapsed_seconds=time.monotonic()-started,time=time.time(),
                   exit_code=self.process.poll(),stderr_codes=self.stderr_summary,**extra)
        with (self.directory/'controller-events.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(value)+'\n')

    def _initialize(self,task_id,instruction,config):
        self.call("init", directory=str(self.directory), config={
            "taskId": task_id, "instruction": instruction,
            "hldCritic": config.get("hld_critic",False),
            "plannerContract":config.get("planner_contract",False),
            "reliableEvidence":config.get("reliable_evidence",False),
            "structuredContext":config.get("structured_context",False),
            "contextEvolution":config.get("context_evolution"),
            "harnessEvolution":config.get("harness_evolution"),
            "collaborationEvolution":config.get("collaboration_evolution"),
            "taskMemoryEnabled":config.get("task_memory_enabled",True),
            "routeExecution":self.route_execution,
            "hldControls":self.hld_controls,
            "goalPolicyV061":config.get('goal_policy_v061',False),
            "contextBudget":{"maxChars":config.get("context_max_chars",24000),
                             "memoryChars":config.get("context_memory_chars",8000)},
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
        if getattr(self,'poisoned',False):raise RunStop('controller reconciliation required after uncertain RPC; no replay')
        if op=='propose' and 'value' in kwargs:
            kwargs['value']=native_proposal(kwargs['value'],self.route_execution or self.hld_controls)
        self.request_serial=getattr(self,'request_serial',0)+1
        request_id=self.request_serial;started=time.monotonic()
        if self.process.poll() is not None:
            self._diagnostic('process_exit',op,request_id,started)
            raise RunStop('controller exited: code '+str(self.process.poll()))
        timeout=getattr(self,'startup_timeout',180) if op in {'ping','init'} else getattr(self,'rpc_timeout',180)
        written=queue.Queue()
        def send():
            try:
                self.process.stdin.write(json.dumps({'op':op,'request_id':request_id,**kwargs},ensure_ascii=False)+'\n')
                self.process.stdin.flush()
                written.put(None)
            except (OSError,ValueError) as exc:written.put(exc)
        writer=threading.Thread(target=send,daemon=True)
        try:
            writer.start()
            error=written.get(timeout=timeout)
            if error is not None:raise OSError('controller pipe write failed') from error
            line = self.messages.get(timeout=max(.001,timeout-(time.monotonic()-started)))
        except (OSError, queue.Empty) as exc:
            self.poisoned=True
            category='rpc_timeout' if isinstance(exc,queue.Empty) else 'pipe_error'
            self._diagnostic(category,op,request_id,started)
            if self.process.poll() is None and hasattr(self.process,'terminate'):self.process.terminate()
            writer.join(timeout=1)
            raise RunStop('controller '+category+': op='+op+'; reconciliation required, no replay') from None
        if line is None:
            self.poisoned=True;self._diagnostic('stdout_closed',op,request_id,started)
            raise RunStop("controller exited")
        try:message = json.loads(line)
        except (ValueError,TypeError):
            self.poisoned=True
            self._diagnostic('invalid_rpc_response',op,request_id,started)
            raise RunStop('controller invalid RPC response; reconciliation required') from None
        if (getattr(self,'strict_ids',False) or 'request_id' in message) and message.get('request_id')!=request_id:
            self.poisoned=True
            self._diagnostic('response_id_mismatch',op,request_id,started)
            raise RunStop('controller response ID mismatch; reconciliation required')
        self._diagnostic('rpc_ok' if message.get('ok') else 'rpc_error',op,request_id,started,
                         error_code=message.get('error_code'),fatal=message.get('fatal',False))
        if not message["ok"]:
            if message.get('fatal'):
                self.poisoned=True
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
                try:self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=5)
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
        self.request_context=threading.local()

    @property
    def spent(self):
        return sum(row["charge_cny"] for row in self.calls.values())

    @contextmanager
    def learning_phase(self, seconds):
        """Fresh bounded reflection time; retain every call, charge and reservation."""
        if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or not math.isfinite(seconds) or not 0<seconds<=1800:
            raise ValueError('learning phase seconds must be in (0,1800]')
        if getattr(self,'_learning_phase_used',False):raise ValueError('learning phase already used')
        self._learning_phase_used=True
        self._phase_deadline=time.monotonic()+seconds
        self._transport_event('learning_phase_started',{'seconds':seconds})
        try:yield self
        finally:
            del self._phase_deadline
            self._transport_event('learning_phase_finished')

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
        post_started=False
        try:
            if payload['model'] not in self.verified_models:
                # For the first version we require a vLLM-compatible server that exposes
                # its enforced context bound. The whole context bounds input tokens;
                # reserve output separately, conservatively, even though they overlap.
                metadata = urllib.request.Request(base + '/models', headers=headers)
                self._transport_event('metadata_start')
                with urllib.request.urlopen(metadata, timeout=seconds(self.config,'metadata_timeout')) as response:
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
            post_started=True
            if self.config.get('completion_transport') == 'curl_http2':
                from .curl_transport import open_completion
                body={**payload, **({'stream':True,'stream_options':{'include_usage':True}} if self.config.get('stream_responses',False) else {})}
                connection=open_completion(base+'/chat/completions',body,headers,
                    seconds(self.config,'request_timeout'),self._transport_event,
                    connect_timeout=seconds(self.config,'connect_timeout'),
                    first_response_timeout=seconds(self.config,'first_response_timeout'),
                    idle_timeout=seconds(self.config,'stream_idle_timeout'))
            else:
                connection=urllib.request.urlopen(request, timeout=seconds(self.config,'request_timeout'))
            with connection as response:
                if self.config.get('stream_responses',False) and 'text/event-stream' in response.headers.get('Content-Type',''):
                    from .streaming import read_completion
                    return read_completion(response, getattr(self,'_phase_deadline',self.start+self.max_seconds))
                return json.load(response)
        except urllib.error.HTTPError as exc:
            body=exc.read().decode('utf-8',errors='replace')
            if key: body=body.replace(key,'[REDACTED]')
            # Upstream messages may echo request text. Persist status/category only.
            (self.path.parent/'transport-error.json').write_text(json.dumps({
                'status':exc.code,'category':'http_error','post_started':post_started},ensure_ascii=False),encoding='utf-8')
            self._transport_event('http_error',{'status':exc.code,'post_started':post_started})
            try: detail=json.loads(body).get('error',{})
            except (ValueError,TypeError,AttributeError):detail={}
            if not isinstance(detail,dict):detail={'message':str(detail)}
            safe_fields = {name: str(detail[name]) for name in ('code', 'type')
                           if name in detail and re.fullmatch(r'[a-zA-Z0-9_.-]{1,64}', str(detail[name]))}
            if safe_fields:
                self._transport_event('provider_error_code', safe_fields)
            if (exc.code == 400 and detail.get('code') == 'Throttling.RateQuota'
                    and detail.get('type') == 'Throttling'):
                # Explicit provider rejection, no output/GUI execution. Keep
                # its monetary reservation; only opt-in bounded retries apply.
                raise ProviderRateLimited('provider rate quota rejected request') from None
            recovered_1210=(exc.code==400 and str(detail.get('code'))=='1210' and detail.get('type')=='upstream_error' and self.config.get('recover_upstream_1210',False))
            quota_rejected=any(str(detail.get(k,'')).lower() in {'insufficient_quota','insufficient_balance','quota_exceeded'} for k in ['code','type'])
            if (exc.code in {401,402,403} or quota_rejected) and self.config.get('provider_hold_file'):
                from .provider_pause import hold_and_wait
                hold_and_wait(self.config,exc.code)
                raise TransientTransport('provider account changed; retry same pending request within cumulative budget') from None
            error=TransientTransport if exc.code in {408,429,500,502,503,504} or recovered_1210 else RunStop
            if error is TransientTransport:
                raise error('model transport failed: HTTP '+str(exc.code),acceptance='unknown' if post_started else 'not_sent') from None
            raise error('model transport failed; charge remains reserved: HTTP '+str(exc.code)) from None
        except Exception as exc:
            from .curl_transport import TransportError
            detail=exc.detail if isinstance(exc,TransportError) else {'exception_type':type(exc).__name__,'errno':getattr(exc,'errno',None)}
            if isinstance(exc,json.JSONDecodeError):
                detail.update(category='malformed_stream_json',position=exc.pos,line=exc.lineno,column=exc.colno)
            elif isinstance(exc,ValueError) and str(exc) in {
                'stream resource limit reached','multiple choices unsupported','unexpected native tool calls',
                'invalid text delta','incomplete stream; reservation retained','invalid SSE object'}:
                detail.update(category='stream_protocol',reason=str(exc))
            self._transport_event('network_error',detail)
            from .streaming import StreamProviderError
            if isinstance(exc,StreamProviderError):
                code=str(exc.detail.get('code',exc.detail.get('type',''))).lower()
                safe_code=code if re.fullmatch(r'[a-z0-9_]{1,80}',code) else 'unclassified'
                (self.path.parent/'transport-error.json').write_text(json.dumps(dict(
                    status=200,category='stream_provider_error',code=safe_code,time=time.time())),encoding='utf-8')
                if code in {'insufficient_quota','insufficient_balance','quota_exceeded','invalid_api_key'} and self.config.get('provider_hold_file'):
                    from .provider_pause import hold_and_wait
                    hold_and_wait(self.config,402 if 'key' not in code else 401)
                    raise TransientTransport('provider account requires attention; pending request retained') from None
            # Do not log endpoint responses, auth headers, or keys.
            diagnostic=str(exc) if isinstance(exc,TransportError) else type(exc).__name__
            raise TransientTransport('model transport failed: '+diagnostic,
                acceptance='not_sent' if not post_started else getattr(exc,'acceptance','unknown')) from None

    def _transport_event(self,phase,error=None):
        ctx=getattr(self.request_context,'value',{})
        with (self.path.parent/'transport-events.jsonl').open('a') as f:
            f.write(json.dumps(dict(phase=phase,detail=error,time=time.time(),
                task_id=self.config.get('task_id'),**ctx))+'\n')

    def complete(self, role, payload):
        payload = dict(payload)
        payload.setdefault('max_tokens', self.config.get('initial_output_tokens', self.config['max_output_tokens']))
        # One output recovery and one transport recovery, at most three requests.
        # Each reserves the same cumulative budget; no GUI action is replayed.
        recovered=set();transport_recovered=0;rate_recovered=0
        logical_request_id=uuid.uuid4().hex
        transport_limit=self.config.get('transport_recoveries',1)
        if not isinstance(transport_limit,int) or not 0<=transport_limit<=4:raise ValueError('Invalid transport recovery configuration')
        rate_limit=self.config.get('rate_limit_recoveries',0)
        if type(rate_limit) is not int or not 0<=rate_limit<=2:raise ValueError('Invalid rate quota recovery configuration')
        maximum=2+transport_limit+rate_limit
        for attempt in range(maximum):
            try:
                return self._complete_once(role, payload,logical_request_id,attempt+1)
            except (OutputTruncated,EmptyOutput,TransientTransport) as exc:
                category='rate_quota' if isinstance(exc,ProviderRateLimited) else 'transport' if isinstance(exc,TransientTransport) else 'output'
                enabled=(rate_limit>0 if category=='rate_quota' else
                         isinstance(exc,OutputTruncated) or self.config.get('bounded_response_recovery',False))
                exhausted=(rate_recovered>=rate_limit if category=='rate_quota' else
                           transport_recovered>=transport_limit if category=='transport' else category in recovered)
                if attempt==maximum-1 or exhausted or not enabled:
                    self._transport_event('recovery_stopped',dict(category=category,attempt=attempt+1,
                        reason='disabled' if not enabled else 'attempt_limit'))
                    raise RunStop(str(exc)+'; recovery '+('disabled' if not enabled else 'attempt limit reached')) from None
                recovered.add(category)
                if category=='transport':transport_recovered+=1
                if category=='rate_quota':rate_recovered+=1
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
                    stream.write(json.dumps({'role':role,'logical_request_id':logical_request_id,'reason':type(exc).__name__,
                        'prior_charge_retained':getattr(exc,'acceptance','unknown')!='not_sent','attempt':attempt+1,
                        'reasoning_effort':payload.get('reasoning_effort'),'max_tokens':payload['max_tokens']})+'\n')
                if not self.testing:
                    delay=(60 if category=='rate_quota' else
                           min(60,self.config.get('transport_backoff_seconds',2)*2**max(0,transport_recovered-1)) if category=='transport' else 2)
                    time.sleep(delay+(random.random() if category=='transport' else 0))

    def _complete_once(self, role, payload,logical_request_id=None,attempt=1):
        cfg = self.config
        from .provider_pause import wait_while_held
        wait_while_held(cfg)
        if not self.testing and cfg.get('allow_live') is True:
            from .provider_pause import current_key
            try: current_key(cfg)
            except OSError as exc: raise RunStop('local credential unavailable before reservation: '+type(exc).__name__) from None
        with self.lock:
            if hasattr(self,'_phase_deadline') and not role.startswith('collaboration_learning'):
                raise RunStop('learning phase cannot resume solving')
            if time.monotonic() >= getattr(self,'_phase_deadline',self.start+self.max_seconds):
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
            if not cfg.get("monetary_limits_disabled",False) and (cfg["budget_cny"] <= 0 or self.spent + reserve > cfg["budget_cny"] + 1e-12):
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
                     'logical_request_id':logical_request_id,'attempt':attempt,
                     'requested_output_tokens':tokens,'reserved_output_tokens':billing_tokens}
            self._record(event)
        self.request_context.value=dict(call_id=call_id,role=role,logical_request_id=logical_request_id,attempt=attempt)
        started = time.monotonic()
        try:response = self.sender(payload)
        except TransientTransport as exc:
            if exc.acceptance=='not_sent':
                with self.lock:
                    if self.shared:self.shared.settle(shared_id,0)
                    self._record({**event,'status':'not_sent','charge_cny':0})
            self._transport_event('request_failed',dict(acceptance=exc.acceptance,elapsed_seconds=time.monotonic()-started))
            raise
        usage = response.get("usage", {})
        choices = response.get('choices', [])
        # Complete responses are archived before validation so a usage anomaly
        # can be reconciled without another paid generation. This is the existing
        # restricted response archive, not the ordinary diagnostics stream.
        with (self.path.parent/'model-responses.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps({'id':call_id,'logical_request_id':logical_request_id,'role':role,
                'max_tokens':tokens,'reserved_output_tokens':billing_tokens,'usage':usage,
                'reasoning_effort':payload.get('reasoning_effort'),'choices':choices},ensure_ascii=False)+'\n')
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
        if co>tokens:self._transport_event('usage_above_requested_within_reservation',dict(requested=tokens,actual=co))
        self._transport_event('request_settled',dict(elapsed_seconds=time.monotonic()-started,usage=usage,charge_cny=charge))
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


class ProviderRateLimited(TransientTransport):
    """Provider explicitly rejected admission; prior reservation is retained."""
    pass


def parse_json(text):
    from .protocol_normalization import decode_object
    return decode_object(text)
