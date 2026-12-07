from pathlib import Path
import hashlib,json
r=Path(__file__).resolve().parent
before=(r.parent/'zh_pair_maintenance.live.py').read_text(encoding='utf8')
s=before
needle="TRANSPORT_STOP = re.compile(r'model transport failed; charge remains reserved: ([A-Za-z_]\\w*); bounded recovery exhausted or disabled')"
addition="\nHTTP_TRANSPORT_STOP = re.compile(r'model transport failed; charge remains reserved: HTTP (502|503|504); bounded recovery exhausted or disabled')"
assert s.count(needle)==1;s=s.replace(needle,needle+addition)
helpers='''def http_transport_code(reason, lane):
    # Scope is deliberately restricted to the registered B/OS lane.
    if lane != lane_path('B/osworld_verified') or not isinstance(reason, str):
        return None
    matched = HTTP_TRANSPORT_STOP.fullmatch(reason)
    return matched[1] if matched else None


def verify_http_terminal_receipts(code, reserved, calls, events, responses):
    """Quarantine a closed HTTP failure, retaining all charges; never retry it."""
    require(code in ('502', '503', '504'), 'unsupported terminal HTTP code')
    require(len(reserved) == 1 and set(reserved) == {max(calls)},
            'HTTP failure must be the final single unresolved request')
    call_id = next(iter(reserved))
    require(reserved[call_id].get('status') == 'reserved'
            and not reserved[call_id].get('usage'), 'HTTP call already has model usage')
    require(not any(row.get('id') == call_id for row in responses),
            'HTTP call has an archived model response; reconcile before continuation')
    starts = [e for e in events if e.get('call_id') == call_id and e.get('phase') == 'completion_start']
    headers = [e for e in events if e.get('call_id') == call_id and e.get('phase') == 'response_headers']
    require(len(starts) == len(headers) == 1
            and headers[0].get('error_type') in tuple('HTTP/' + v + ':' + code for v in ('1.0', '1.1', '2'))
            and type(starts[0].get('time')) in (int, float)
            and type(headers[0].get('time')) in (int, float)
            and math.isfinite(starts[0]['time']) and math.isfinite(headers[0]['time'])
            and starts[0]['time'] <= headers[0]['time'],
            'HTTP status receipt is missing, conflicting, or not bound to the final call')


'''
assert s.count('def terminal_reason(error, lane=None):')==1;s=s.replace('def terminal_reason(error, lane=None):',helpers+'def terminal_reason(error, lane=None):')
needle='                if reason in (LIMIT_REASON, ROLE_RECEIPT_REASON, RETRIEVAL_RECEIPT_REASON,'
assert s.count(needle)==1;s=s.replace(needle,"                if http_transport_code(reason, lane):\n                    return reason\n"+needle)
needle="        reason = terminal_reason(result.get('error'))"
assert s.count(needle)==1;s=s.replace(needle,"        reason = terminal_reason(result.get('error'), lane)")
needle="        if transport:\n            events = [json.loads(line) for line in (ep / 'transport-events.jsonl').read_text().splitlines() if line]"
replacement="""        http_code = http_transport_code(reason, lane)
        if http_code:
            events = [json.loads(line) for line in (ep / 'transport-events.jsonl').read_text().splitlines() if line]
            response_file = ep / 'model-responses.jsonl'
            responses = [json.loads(line) for line in response_file.read_text().splitlines() if line] if response_file.exists() else []
            verify_http_terminal_receipts(http_code, reserved, calls, events, responses)
        elif transport:
            events = [json.loads(line) for line in (ep / 'transport-events.jsonl').read_text().splitlines() if line]"""
assert s.count(needle)==1;s=s.replace(needle,replacement)
compile(s,'zh_pair_maintenance.py','exec');(r/'zh_pair_maintenance.py').write_text(s,encoding='utf8',newline='\n')
oldhash=hashlib.sha256(before.encode()).hexdigest();newhash=hashlib.sha256(s.encode()).hexdigest()
cycle=(r.parent/'maintenance_cycle.live.py').read_text(encoding='utf8');oldcycle=hashlib.sha256(cycle.encode()).hexdigest()
assert cycle.count("'zh_pair_maintenance.py': '"+oldhash+"'")==1
cycle=cycle.replace("'zh_pair_maintenance.py': '"+oldhash+"'","'zh_pair_maintenance.py': '"+newhash+"'")
compile(cycle,'maintenance_cycle.py','exec');(r/'maintenance_cycle.py').write_text(cycle,encoding='utf8',newline='\n')
(r/'PATCH.json').write_text(json.dumps({'scope':'B/osworld_verified terminal HTTP 502/503/504 recognition and strict quarantine proof','old_maintenance_sha256':oldhash,'new_maintenance_sha256':newhash,'old_cycle_sha256':oldcycle,'new_cycle_sha256':hashlib.sha256(cycle.encode()).hexdigest(),'unknown_request_replay':False,'ledger_edits':False,'agent_graph_or_budget_changes':False},indent=2),encoding='utf8')
print(newhash)
