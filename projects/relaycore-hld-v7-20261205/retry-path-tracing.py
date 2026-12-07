"""Stage a single new attempt without modifying the eight-task campaign."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HOME = Path('/mnt/sdb/home/lizh639')
BASE = HOME / 'tb2-v7-relaycore-flash-eight-20261205'
ROOT = HOME / 'tb2-v7-relaycore-path-tracing-retry-20261205'
TASK = 'path-tracing'
ENDPOINT = 'https://api.relaycore.cn/v1/messages'
CODE = 'upstream_reasoning_only'
TEST = r"""
import assert from 'node:assert/strict';
import {guardedFetch} from './kz/provider-guard.mjs';
const endpoint = 'https://api.relaycore.cn/v1/messages';
process.env.DSH_EXPECT_ENDPOINT = endpoint;
const sse = (...events) => new Response(events.map(value=>'data: '+JSON.stringify(value)+'\n\n').join(''),
  {headers:{'content-type':'text/event-stream'}});
const error = code => sse({type:'error',error:{code}});
const complete = () => sse(
  {type:'message_start',message:{usage:{input_tokens:10,output_tokens:0}}},
  {type:'content_block_start',index:0,content_block:{type:'text',text:'ok'}},
  {type:'content_block_stop',index:0},
  {type:'message_delta',delta:{stop_reason:'end_turn'},usage:{output_tokens:2}},
  {type:'message_stop'});
for (const [label,responses,success,expected] of [
  ['recovery',[error('upstream_reasoning_only'),complete()],true,2],
  ['repeated',[error('upstream_reasoning_only'),error('upstream_reasoning_only')],false,2],
  ['unrelated',[error('upstream_stream_error')],false,1]
]) {
  let sends=0,now=1000;
  const reserved=[],settled=[],forwarded=[];
  const body=JSON.stringify({model:'deepseek-flash',thinking:{type:'disabled'},stream:true,max_tokens:16384});
  const budget={
    async reserve(url){assert.equal(url,endpoint);reserved.push('lease-'+reserved.length);return reserved.at(-1);},
    async settle(lease,usage){settled.push([lease,usage]);if(!usage)throw Error('usage_unavailable');},
    async halt(){forwarded.push('halt');}
  };
  const fetch=guardedFetch(async(url,init)=>{
    assert.equal(init.body,body);return responses[sends++];
  }, {directory:'./'+label,budget,clock:()=>now,sleep:async delay=>{now+=delay;}});
  if(success) {
    const response=await fetch(endpoint,{body});
    assert.match(await response.text(),/"text":"ok"/);
    assert.equal(forwarded.length,0);
    assert.equal(settled[1][1].output_tokens,2);
  } else {
    await assert.rejects(fetch(endpoint,{body}),/usage_unavailable/);
    assert.equal(forwarded.length,1);
  }
  assert.equal(sends,expected);
  assert.equal(new Set(reserved).size,expected);
  assert.deepEqual(settled[0],[reserved[0],null]);
}
console.log('3 transport checks passed');
"""


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def replace(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new, 1)


def rewrite_archive(stage, old_guard):
    src = BASE / 'hld-old.tar.gz'
    lock = read(BASE / 'algorithm-source-lock.json')['arms']['hld-old']['sources']
    sources, guard_hash = {}, None
    with tarfile.open(src, 'r|gz') as parent, tarfile.open(str(stage/src.name), 'w|gz', compresslevel=2) as output:
        for member in parent:
            data = parent.extractfile(member) if member.isfile() else None
            if member.name == 'kz/provider-guard.mjs':
                original = data.read()
                assert hashlib.sha256(original).hexdigest() == old_guard
                content = replace(original.decode(), 'let held=null,retryAt=0;',
                                  'let held=null,retryAt=0,reasoningOnlyRecovered=false;')
                boundary = "      if(['quota','credentials','refusal','invalid_request'].includes(kind)) {"
                recovery = """      // RelayCore can send an error event after HTTP 200 without final usage.
      // Retain the first lease and reserve a separate bounded attempt.
      if(url==='https://api.relaycore.cn/v1/messages' && response.status===200 &&
          streamError && safeCode(streamError)==='upstream_reasoning_only' &&
          totalUsage(usage)===null && !reasoningOnlyRecovered && attempt+1<maxAttempts) {
        await retainUnknown(lease);
        reasoningOnlyRecovered=true;
        record({event:'relaycore_reasoning_only_recovery',lease,attempt:attempt+1});
        retryAt=clock()+5000;
        continue;
      }
"""
                value = replace(content, boundary, recovery+boundary).encode()
                guard_hash = hashlib.sha256(value).hexdigest()
                member.size = len(value)
                data = io.BytesIO(value)
            elif member.name.startswith('hld-old/src/') and member.isfile():
                value = data.read()
                sources[member.name.removeprefix('hld-old/src/')] = hashlib.sha256(value).hexdigest()
                data = io.BytesIO(value)
            output.addfile(member, data)
    assert sources == lock and len(sources) == 36 and guard_hash
    return guard_hash


def stage():
    assert not ROOT.exists()
    seals = read(BASE/'ready.json')['files']
    assert all(digest(BASE/name) == sha for name, sha in seals.items())
    original = next(r for r in read(BASE/'health.json')['rows'] if r['task'] == TASK)
    result = original['result']
    assert original['state'] == 'engineering_failure' and result['provider']['code'] == CODE
    assert result['actual_http_attempts'] == 18 and result['usage']['unknownUsageRequests'] == 1
    old_guard = read(BASE/'protocol-recovery-lock.json')['frozen_guard_sha256']
    work = Path(tempfile.mkdtemp(prefix='.tb2-relaycore-path-retry-', dir=HOME))
    for name in seals.keys() - {'hld-old.tar.gz'}:
        shutil.copy2(BASE/name, work/name)
    guard = rewrite_archive(work, old_guard)
    for name in ('dependencies','dependency-cache','image-cache','environment-locks','venv'):
        (work/name).symlink_to((BASE/name).resolve(), target_is_directory=True)
    tasks = read(BASE/'tasks.json')
    tasks['tasks'] = [r for r in tasks['tasks'] if r['name'] == TASK]
    write(work/'tasks.json', tasks)
    claims = read(BASE/'claimed-pending.json')
    claims['rows'] = [r for r in claims['rows'] if r['task'] == TASK]
    job = claims['rows'][0]['job']
    write(work/'claimed-pending.json', claims)
    history = read(BASE/'historical-control.json')
    history['tasks'] = [r for r in history['tasks'] if r['name'] == TASK]
    write(work/'historical-control.json', history)
    exp = read(BASE/'experiment.json')
    assert exp['per_run_cny'] == 20 and exp['solver_seconds'] == 7200
    exp.update(task_count=1, trial_count=1, concurrency=1, campaign_cny=20)
    write(work/'experiment.json', exp)
    proto = read(BASE/'protocol.json')
    proto.update(experiment=exp, shared_provider_guard_sha256=guard, selection=[TASK],
                 total_trials=1, max_trials_with_retry=1, concurrency={'total':1,'per_method':1})
    proto['budget']['campaign_cny'] = 20
    write(work/'protocol.json', proto)
    write(work/'protocol-recovery-lock.json', {'source':str(BASE/'hld-old.tar.gz'),
          'original_guard_sha256':old_guard, 'frozen_guard_sha256':guard})
    budget = read(BASE/'budget-profile.json')
    assert (budget['endpoint'],budget['requests_per_task'],budget['tools_per_task'],
            budget['task_limit_microcny']) == (ENDPOINT,400,600,20_000_000)
    budget.update(jobs=[job], campaign_limit_microcny=20_000_000)
    write(work/'budget-profile.json', budget)
    (work/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json') == read('protocol.json')['experiment'] == {exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']] == [{TASK!r}]
    assert [(r['task'],r['arm'],r['stage']) for r in read('claimed-pending.json')['rows']] == [({TASK!r},'hld-old','first')]
""")
    campaign = work/'campaign.py'
    text = replace(campaign.read_text(),'PORT=33852','PORT=33853')
    text = replace(text,'port=55852','port=55853')
    text = replace(text,'if len(active)>=3:break','if len(active)>=1:break')
    text = replace(text,'total_trials=8,retry_batches=0,total_concurrency=3',
                   'total_trials=1,retry_batches=0,total_concurrency=1')
    campaign.write_text(text)
    capacity = work/'tb_capacity_policy.py'
    text = replace(capacity.read_text(),' if len(active)>=3:return False',f""" # Leave priority with the original queue. With no undispatched original jobs,
 # the original active count can only decrease.
 try:
  original=json.loads(Path({str(BASE/'health.json')!r}).read_text())
 except (OSError,ValueError):
  return False
 if len(original.get('active',[]))>=3 or any(
     row['state']=='pending' for row in original['rows']):
  return False
 if len(active)>=1:return False""")
    capacity.write_text(text)
    (work/'test-reasoning-only.mjs').write_text(TEST)
    with tempfile.TemporaryDirectory(dir=work) as testdir:
        subprocess.run(['tar','-xzf',str(work/'hld-old.tar.gz'),'-C',testdir,
                        'kz/provider-guard.mjs','kz/spending-client.mjs','kz/messages-protocol.mjs','node'],check=True)
        shutil.copy2(work/'test-reasoning-only.mjs',testdir)
        subprocess.run([str(Path(testdir)/'node/bin/node'),'test-reasoning-only.mjs'],cwd=testdir,check=True)
    write(work/'ready.json', {'passed':True,'files':{n:digest(work/n) for n in seals}})
    validation = read(BASE/'validation.json')
    validation.update(limits=exp, selected=[TASK], patched_guard_sha256=guard,
                      original_attempt=original['attempt_id'], offline_transport_checks=3)
    write(work/'validation.json',validation)
    shutil.copytree(BASE/'smoke',work/'smoke')
    subprocess.run([work/'venv/bin/python',work/'campaign.py'],cwd=work,check=True)
    work.rename(ROOT)
    print(ROOT,flush=True)


if __name__ == '__main__':
    assert sys.argv[1:] in ([], ['launch'])
    if sys.argv[1:]:
        subprocess.run([ROOT/'venv/bin/python',ROOT/'dispatch.py','launch'],cwd=ROOT,check=True)
    else:
        stage()
