"""Bind frozen R12 candidates to the five-suite runner, in this process only.

Call install(bundle) AFTER five.init(). The original R11 files, transport, worker
identity and source locks remain in force. Install all arms before starting workers.
"""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from types import FunctionType

import adapter
import engine
import five
from engine import ROOT, read, digest, check

PINS={
    'b52563ca06736377bc15fe7ab548dcef5e220d72950ca754f55e791f60d77669':
        'a6ade967ed9b2d6f36e21c30470e4a605116345c9bd13c76beacfd77e641d1d2',
    'cb38e1f501e991b9d7820589432f6fcbfa67101938c9abb4ad77a7695767ef5b':
        '078a1a205873ad91ada08eca977f0600ee396b5c13d22b0f9150b4b457fe45f5',
}
LOADER='c3670e00bd76e34e2ece0b0a24fd63e91845c4e68cbca0672d2b6b66febca21e'
ADAPTER='1a2ad45a3b89a0c9f7aa28ebd1efb8b74a7d429ac6c4fa2e0cd72509bd6970b0'
BUILD='2421cb912bdd5066fc53749ef3a592406eb9234f9fe7068550c008d5c0667b07'
BASE_PREPARE=adapter.prepare_files


def sha(p):
    return sha256(Path(p).read_bytes()).hexdigest()


def inspect_bundle(bundle):
    d=Path(bundle).resolve(strict=True)
    release=read(d/'release.json')
    source=release['source']
    model=release['model_sha256']
    policy=read(d/'policy.json')
    check(PINS.get(model)==source and source and release['build_sha256']==BUILD,'unregistered R12')
    check(release['parent']==five.B['candidate']==engine.SOURCE and
          release['baseline']==five.B['baseline']==five.ex.NATIVE,'R12 lineage')
    check(policy=={'workflow':{'rules':[{'model_sha256':model}]}} and
          sha(d/'policy.json')==release['policy_sha256']==digest(policy),'R12 policy')
    tree=d/'frozen_delta'
    files={p.name:sha(p) for p in tree.glob('*.mjs') if p.resolve()==p and p.is_file()}
    check(len(files)==47 and files==release['files'] and digest(files)==source and
          tree.resolve()==tree and set(files)=={p.name for p in tree.iterdir()},'R12 source')
    return tree,model,source,policy


def _loader(model,source,policy):
    path=ROOT/'pair-loader.mjs'
    check(sha(path)==LOADER and sha(adapter.__file__)==ADAPTER,'unexpected five-suite adapter')
    text=path.read_text()
    changes=[
        (five.B['candidate'],source),
        ('native?44:45','native?44:47'),
        ('if(digest(policy)!==policyId||',f"if(native||policyId!=='{digest(policy)}'||digest(policy)!==policyId||"),
        ('sourceCount:src.length,',f"transferModel:'{model}',sourceCount:src.length,"),
    ]
    for old,new in changes:
        check(text.count(old)==1,'loader changed '+old)
        text=text.replace(old,new)
    return text.encode()


def verify_identity(info,job,audit):
    proof=read(audit/'pair-identity.json')
    check(all(proof[k]==job[k] for k in ('experiment','task','arm','source','workerId','policy','policyId'))
          and job['source']==info['source'] and job['policy']==info['policy']
          and proof['workerId']==info['worker'] and proof['transferModel']==info['model']
          and proof['loader']==info['loader'] and proof['sourceCount']==47
          and digest(proof['files'])==info['source'] and proof['config']['trainingPolicy']==info['policy']
          and proof['route']['model']==five.MODEL and proof['route']['reasoningEffort']=='low',
          'R12 live identity')
    logs=list((audit/'kz').glob('*.jsonl'))
    check(len(logs)==1,'R12 journal')
    for e in engine.lines(logs[0]):
        if e['event']=='transfer_decision':
            check(e['model']==info['model'] and e['phase'] in ('opening','route'),'R12 selection drift')
        if e['event'] in ('evo_started','evo_committed','evo_skipped'):
            check(e['transfer']['model']==info['model'],'R12 execution drift')


def install(bundle):
    tree,model,source,policy=inspect_bundle(bundle)
    bound=getattr(engine.make,'r12',())
    check(source not in bound and engine.WORKER==five.B['worker'] and
          engine.prepare_files is not BASE_PREPARE,'duplicate R12 or five.init missing')
    loader=_loader(model,source,policy)
    info=dict(source=source,model=model,worker=engine.WORKER,policy=policy,
              loader=sha256(loader).hexdigest(),adapter=sha(__file__),
              behavior=digest(['r12',source,policy]))
    make=engine.make
    prepare=adapter.prepare_files
    invoke=engine.invoke

    def make_job(row,arm,exp,policy,prefix=None):
        job=make(row,arm,exp,policy,prefix)
        if policy==info['policy']:
            check(arm=='parent' and row['split']=='validation' and not prefix,'R12 fresh validation only')
            job['source']=source
        return job

    def prepare_job(job,tmp):
        if job['source']!=source:
            check(job['policy']!=info['policy'],'R12 source mismatch')
            return prepare(job,tmp)
        check(job['policy']==info['policy'] and job['policyId']==digest(info['policy']) and
              job['workerId']==info['worker'] and job['arm']=='parent' and job['split']=='validation'
              and all(job['prefix_'+field]==0 for field in engine.EMPTY),'R12 worker binding')
        # Only the private adapter root is redirected. Original EVO, SDK, worker,
        # transport overlays and job hash checks operate on the selected files.
        private=tmp/'candidate'
        private.mkdir(mode=0o700)
        (private/'frozen_delta').symlink_to(tree)
        (private/'pair-stream.mjs').symlink_to(ROOT/'pair-stream.mjs')
        (private/'pair-loader.mjs').write_bytes(loader)
        selected=FunctionType(BASE_PREPARE.__code__,dict(BASE_PREPARE.__globals__,ROOT=private),
                              BASE_PREPARE.__name__,BASE_PREPARE.__defaults__)
        overrides=selected(job,tmp)
        src=adapter.EVO/'src'
        check(overrides[src].resolve()==tree and sha(tmp/'host/pair-loader.mjs')==info['loader']
              and read(tmp/'policy.json')==info['policy'],'R12 prepared files')
        overrides[src]=tree
        return overrides

    def run(job,spec,audit,parent=None,test_gate=None):
        result=invoke(job,spec,audit,parent,test_gate)
        if job['source']==source:verify_identity(info,job,audit)
        return result

    make_job.r12=bound+(source,)
    engine.make=make_job
    adapter.prepare_files=prepare_job
    engine.invoke=run
    return dict(info,policy=read(Path(bundle)/'policy.json'))


PROBE="""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {workerId} from './evolution/protocol.mjs';
import {digest} from './src/policy.mjs';
import {route} from './host/transport.mjs';
import {installSolver} from './host/pair-loader.mjs';
import * as plugin from './src/plugin.mjs';
import {modelId,select} from './src/selector12.mjs';
const policy=JSON.parse(readFileSync('policy.json'));
const job=JSON.parse(readFileSync('probe.json'));
assert.equal(workerId,job.workerId);
assert.deepEqual(policy,job.policy);
assert.equal(digest(policy),job.policyId);
assert.equal(policy.workflow.rules[0].model_sha256,modelId);
assert.equal(route.model,'gpt-6.1-terra');
assert.equal(route.reasoningEffort,'low');
assert.equal(typeof installSolver,'function');
assert.equal(typeof plugin.apply,'function');
assert.equal(select({},'opening').reason,'no_signal');
assert.equal(select({},'route').reason,'no_signal');
"""


def preflight(info,row):
    """Exercise the overlay and import the actual mounted modules; no model or tools."""
    with tempfile.TemporaryDirectory(prefix='r12-check-') as name:
        tmp=Path(name)
        exp=digest(['r12-check',row,info])
        job=engine.make(row,'parent',exp,info['policy'])
        check(job['source']==info['source'] and job['policyId']==digest(info['policy']),'R12 preflight job')
        overrides=engine.prepare_files(job,tmp)
        (tmp/'src').symlink_to(overrides[adapter.EVO/'src'])
        for item in ('evolution','profiles','package.json'):
            (tmp/item).symlink_to(adapter.EVO/item)
        (tmp/'node_modules').symlink_to(ROOT/'assets/kz/node_modules')
        (tmp/'probe.json').write_text(json.dumps(job))
        check(sha(tmp/'host/pair-loader.mjs')==info['loader'],'R12 loader drift')
        node=str(ROOT/'assets/node/bin/node')
        subprocess.run([node,'--check','worker.mjs'],cwd=tmp,check=True,timeout=20)
        subprocess.run([node,'--preserve-symlinks','--input-type=module','-e',PROBE],
                       cwd=tmp,check=True,timeout=45)
        return dict(source=job['source'],policy=job['policyId'],worker=job['workerId'],
                    loader=info['loader'],model=info['model'],transport=sha(tmp/'host/transport.mjs'),
                    stream=sha(tmp/'infra/pair-stream.mjs'),guard=sha(tmp/'infra/pair-responses.mjs'))
