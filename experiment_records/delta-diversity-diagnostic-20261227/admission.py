"""Read-only extract of first-planning events in earlier paired Delta continuations."""
from pathlib import Path
import collections, json, sys, gzip
def summarize(path,obs):
    d=Path(path)
    assert (d.parts[0] in ('swe-verified-r2-extra5-20261224','dsh-v4-rs200-official-20261223-r2',
            'swe-verified-r2-clean60-20261224','swe-verified-r2-clean60-t14-20261224','tb-app-fork-20261225')
            and d.parts[-2]=='delta_v4' and Path.cwd() in d.resolve().parents and '..' not in d.parts)
    device=d/'audit/device'
    meta=json.loads((device/'identity.json').read_bytes())
    assert meta['observations']==obs and meta['source']=='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea'
    cfg=meta['config'];logs=list((device/'kz').glob('*.jsonl'))
    assert len(logs)==1
    origin=None;omitted=0;later=False;planned=False;initial=None;gate=collections.Counter();n=0;before=None;ex=0
    rejected=set()
    for l in logs[0].open():
        r=json.loads(l)
        if r['event']=='semantic_prelude_gate' and not planned:
            rejected.add(r['callId'])
            gate[r['decision'].get('reason','unknown')]+=1
        if r['event']=='outcome':n+=1
        if r['event']=='semantic_planner_started' and not planned:
            planned=True;before=n
        if r['event']=='semantic_route_selected' and initial is None:
            initial=len(r.get('proposed_ids',[]));origin=r.get('source')
        if r['event']=='semantic_planner_started' and initial is not None:later=True
        if r['event']=='semantic_secondary_proposal_omitted' and not later:omitted+=1
        if r['event']=='semantic_route_execution':ex+=1
    calls={}
    first=None;accepted=None;held=False
    for l in (d/'audit/dsh.jsonl').open():
        e=json.loads(l)
        if e['type']=='tool_call':
            calls[e['callId']]=e
        if e['type']!='tool_result':continue
        row=calls.pop(e.get('callId'),None)
        if not row:continue
        tool=row['tool'];inp=row.get('input');result=str(e.get('result',''))
        if tool.startswith('kz_') or tool in ('skill','exit_plan_mode') or not isinstance(inp,dict):continue
        x=signature(tool,inp,'tb-app-fork' in path and 'appworld' in json.loads((d/'official.json').read_bytes())['benchmark'].lower())
        if first is None:
            first=x
            held=row['callId'] in rejected
        if re.search(r'"executed"\s*:\s*false',result[:190]) or (e['status']=='error' and tool in ('edit','write')):continue
        accepted=x;break
    return dict(first=first,accepted=accepted,blocked_first=held,recon=cfg.get('semanticReconnaissanceSteps'),planned=planned,prior=before,
                gates=dict(gate),source=origin,omitted=omitted,first_candidates=initial,executions=ex)
result={path:summarize(path,obs)for path,obs in PATHS}
sys.stdout.buffer.write(gzip.compress(json.dumps(result).encode()))
