"""SWE-Verified adapter. A per-attempt transport overlay, untouched plugin trees."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import types
from delta2_evo.datasets.build import digest
from delta2_evo.datasets.host import bind
from delta2_evo.deployment import launch

ROOT = Path(__file__).resolve().parent
EVO = ROOT/'delta2_evo'
SOURCE = '36caad6b0176451245429cee2ddf433794aa3083f7cc2c9c7cc233972d7c3bc6'
WORKER = '4dc09f1a6eda529353b5040dc6f4d1c88050ee1c6fabab85d53fb787711bf647'


def checked(path, sha):
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=sha:
        raise RuntimeError('adapter input changed: '+str(path))
    return data.decode()


def prepare_files(job, tmp):
    """One private overlay directory per process, with no credentials or mutable shared state."""
    frozen = True
    source = ROOT/('native' if job['source']=='7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1' else 'v3')
    files = sorted(source.glob('*.mjs'))
    sums = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if job['source'] not in ('7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1','e47c9e823b5e6d4de3705f3f0444dc79d0994870aa346579ba14bf038562145a') or digest(sums if job['source']=='7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1' else list(sums.items())) != job['source']:
        raise RuntimeError('source mismatch for '+job['arm'])
    host=tmp/'host'
    infra=tmp/'infra'
    host.mkdir()
    infra.mkdir()
    solver=checked(EVO/'host/solver.mjs','352cfeeda11e71613bff69cc7a895f71c536e24521c61c91c8dbd7294062b384')
    worker=checked(EVO/'deployment/worker.mjs','a0c9cb96b0220b800aa0e837b42c750673f8969e2a9db70ec83c1616c6816c46')
    responses=checked(EVO/'infra/responses.mjs','534f938a0d0ea0aba1f60af3361a3701d3a1d0e3f4a8ba9663d248659dddfe05')
    # Use exactly the same SDK adapter and metered request hooks for both arms.
    # The original study-only entry accepts SWE-Gym parent jobs, so replace only
    # that binding with the two-arm loader and keep its byte-exact input for workerId.
    body=solver.split('export async function installSolver(',1)[0]
    prelude='\n'.join(line for line in body.splitlines() if "from '../src/" not in line)
    prelude=prelude.replace('../infra/responses.mjs','../infra/pair-responses.mjs')
    if 'const guard=createResponsesGuard({...config,maxRequests:profile.maxRequests});' not in prelude:
        raise RuntimeError('transport changed')
    (host/'transport.mjs').write_text(prelude+'\nexport {registerTransport};\n')
    shutil.copyfile(EVO/'host/solver.mjs',host/'solver.mjs')
    shutil.copyfile(ROOT/('native-loader.mjs' if job['source']=='7f6523d7b879ebedf5f1748e7b7a5fd9d7585cde21a82e1e0b32976fb65940a1' else 'pair-loader.mjs'),host/'pair-loader.mjs')
    shutil.copyfile(EVO/'src/review-client.mjs',host/'review-client.mjs')
    (tmp/'worker.mjs').write_text(worker.replace('../host/solver.mjs','../host/pair-loader.mjs'))
    if frozen:
        # The parent study prohibits Monitor. Only the historical Delta arm has one.
        responses=responses.replace("ctx.role === 'monitor' ||","(ctx.role === 'monitor' && !['parent','child'].includes(arm)) ||")
    shutil.copyfile(EVO/'infra/responses.mjs',infra/'responses.mjs')
    stream = checked(ROOT/'pair-stream.mjs', '2636a89ba7c932b81ddab50618a0902fdfd83e679a5ba1f94ade41c137a78223')
    if responses.count("from './stream.mjs'") != 1: raise ValueError('stream import drift')
    (infra/'pair-stream.mjs').write_bytes(stream.encode())
    responses = responses.replace("from './stream.mjs'", "from './pair-stream.mjs'")
    from transport_fix import guard
    responses=guard(responses)
    field = 'tool_issue:result?.toolIssue??undefined,'
    if responses.count(field) != 1: raise ValueError('tool issue logging drift')
    responses = responses.replace(field, field + ' tool_alignment:result?.alignment??undefined,')
    signal="      event('request', { lease, attempt, retryOf,"
    if responses.count(signal)!=1:raise ValueError('wire drift')
    responses=responses.replace(signal,'''      if(ctx.role==='solver') {
        const probeIds=[...new Set(body.match(/route-check-[a-f0-9]{12}/g)??[])];
        if(probeIds.length)record('wire82',{lease,logical_request:ctx.number,probeIds});
      }
'''+signal)
    (infra/'pair-responses.mjs').write_bytes(responses.encode())
    shutil.copyfile(EVO/'infra/stream.mjs',infra/'stream.mjs')
    (tmp/'policy.json').write_text(json.dumps(job['policy']))
    return {EVO/'host':host,EVO/'src':source,EVO/'infra':infra,EVO/'deployment/worker.mjs':tmp/'worker.mjs'}


