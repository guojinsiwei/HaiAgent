"""Diagnostic only. Never publish a production score or any original verifier output."""
import sys,json,os,uuid,re
from pathlib import Path

if __name__=='__main__' and sys.argv[1:]==['counts']:
    s=Path('/tmp/verifier-run.log').read_text(errors='replace')
    signals={
       'unresolved_dns':r'name or service not known|temporary failure in name resolution|nodename nor servname|gaierror|could not resolve host',
       'unreachable_network':r'network is unreachable|no route to host',
       'failed_connections':r'connectionerror|failed to establish a new connection|connection refused|connecterror',
       'proxy':r'proxyerror|proxy error',
       'timeouts':r'read timed out|connecttimeout|connect timeout|timed out',
       'ssl_errors':r'sslerror|certificate verify failed',
       'httpbin':r'httpbin\.(com|org)',
       'loopback':r'localhost|127\.0\.0\.1',
       'assert_errors':r'assertionerror',
       'install_errors':r'no matching distribution found|failed building wheel',
    }
    # Count exception groups by category, without exporting paths, names, or test text.
    body=re.split(r'(?m)^=+ FAILURES =+\s*$',s)[-1]
    body=re.split(r'(?m)^=+ (?:warnings summary|short test summary info|[0-9]+ failed).*$',body)[0]
    split=re.split(r'(?m)^_{3,} ([^\n]+) _{3,}\s*$',body)[1:]
    headers=split[0::2]
    groups=split[1::2]
    counts={k:sum(bool(re.search(p,g,re.I)) for g in groups) for k,p in signals.items()}
    counts['dns_and_httpbin']=sum(bool(re.search(signals['unresolved_dns'],g,re.I) and re.search(signals['httpbin'],g,re.I)) for g in groups)
    report=json.loads(Path('/logs/verifier/report.json').read_bytes())['psf__requests-1921']['tests_status']
    for category in ('PASS_TO_PASS','FAIL_TO_PASS'):
        aligned=network=0
        for node in report[category]['failure']:
            name='.'.join(node.split('::')[1:])
            matches=[g for h,g in zip(headers,groups) if name==h.strip()]
            if len(matches)!=1:continue
            aligned+=1
            g=matches[0]
            if re.search(signals['unresolved_dns'],g,re.I) and re.search(signals['httpbin'],g,re.I):
                network+=1
        counts[category+'_matched']=aligned
        counts[category+'_network']=network
    print(json.dumps(dict(sections=len(groups),groups_with=counts)))
elif __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    import env_swe,hashlib,datetime
    from evaluator.official import material,bind,PARSER,HERE,FLAGS,CLEAN,BASH,SCRIPT,docker
    item=next(r for r in json.loads(env_swe.TASKS.read_bytes()) if r['task']=='psf__requests-1921')
    cmd=['run','-i',*FLAGS,'--name','mot-net-probe-'+uuid.uuid4().hex,
             '--tmpfs','/logs:rw,nosuid,nodev,size=192m','--cap-add','DAC_OVERRIDE',
             *bind(material(item),'/tests'),*bind(PARSER,'/opt/paired-parser'),*bind(HERE/'wheels','/opt/offline-wheels'),
             *bind(HERE/'summary.py','/opt/score_summary.py'),*bind(Path(__file__),'/opt/net_probe.py'),
             '--entrypoint',CLEAN[0],item['image_id'],*CLEAN[1:],*BASH,
             SCRIPT+'\n/opt/paired-parser/python/bin/python3 -I /opt/net_probe.py counts',
             'grade',item['commit'],item['task'],item['repo']]
    os.umask(0o077)
    artifact=Path(__file__).resolve().parent/'requests-1921.json'
    records={}
    assert not artifact.exists()
    for arm in ('empty','fixed','ead'):
        patch=b''
        if arm!='empty':
            folder=env_swe.ROOT/'runs'/arm/item['task']/'attempt-01'
            receipt=json.loads((folder/'official.json').read_bytes())
            assert receipt['submitted'] and receipt['commit']==item['commit']
            patch=(folder/'submission.diff').read_bytes()
            assert hashlib.sha256(patch).hexdigest()==receipt['patch_sha256']
        cmd[cmd.index('--name')+1]='mot-net-probe-'+uuid.uuid4().hex
        p=docker(cmd,check=False,timeout=160,input=patch)
        assert p.returncode==0
        result={}
        for line in p.stdout.splitlines():
            msg=json.loads(line)
            result.update({k:v for k,v in msg.items() if k in ('status','score','tests','sections','groups_with')})
        assert result['status']=='graded' and 'groups_with' in result
        if arm!='empty':assert result['tests']==receipt['tests'] and result['score']==receipt['score']
        records[arm]={'score':result['score'],'patch_bytes':len(patch),'patch_sha256':hashlib.sha256(patch).hexdigest()}
        for key in ('PASS_TO_PASS','FAIL_TO_PASS'):
            passed,failed=result['tests'][key]
            aligned=result['groups_with'][key+'_matched']
            dns=result['groups_with'][key+'_network']
            records[arm][key]=dict(passed=passed,failed=failed,matched=aligned,httpbin_dns_errors=dns)
        print(arm,json.dumps(records[arm]),flush=True)
    doc=dict(task=item['task'],base=item['commit'],image=item['image_id'],network='none',type='diagnostic_counts_only',
             generated=datetime.datetime.now(datetime.timezone.utc).isoformat(),
             method='Match each failed official node uniquely to its pytest failure heading and count co-occurrence of an HTTPBin host and a DNS resolution error. No simulation or exclusion of cases.',
             results=records)
    with artifact.open('x') as out:json.dump(doc,out,indent=2)

