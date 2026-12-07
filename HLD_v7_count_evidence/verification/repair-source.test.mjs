import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp,rm,writeFile,stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {refreshRepairSource,repairSourceTarget,sourceExcerpt} from '../src/repair-source.mjs';
import {fixture,replaySourceCutoff} from './replay-repair-source.mjs';

test('the E233 solver panel includes existing source lines at its contemporaneous file version',()=>{
  const {task,policy}=replaySourceCutoff();
  const projection=task.panel(policy).result.repair_source;
  assert.equal(projection.version,fixture.version);
  assert.deepEqual(projection.receipts,['E231','E232','E233']);
  assert.equal(projection.start_line,58);
  assert.match(projection.excerpt,/58: int main\(\)/);
  assert.match(projection.excerpt,/R r=ray\(cen,d\)/);
  assert.ok(projection.excerpt.length<=1400);
  assert.ok(!projection.excerpt.includes('0.99'));
  task.state.evidenceNext++;
  assert.equal(task.panel(policy).result.repair_source,undefined);
});

test('ordinary checks, ambiguous source requests, preexisting sources, and stale versions have no repair snippet',async()=>{
  for (const change of [
    s=>{delete s.evidence.E233.repeatedScratchProbe;},
    s=>{s.delivery.requested_artifacts.push('other.c');},
    s=>{s.artifacts['image.c'].baseline=fixture.version;},
    s=>{s.dependencies['image.c']='file:'+'a'.repeat(64);},
    s=>{s.delivery.requested_artifacts=['../image.c'];},
    s=>{s.evidence.E233.dependenciesBefore['image.c']='missing';}
  ]) {
    const {task}=replaySourceCutoff();change(task.state);
    assert.equal(repairSourceTarget(task.state),null);
    await refreshRepairSource('/unused',task.state);
    assert.equal(task.state.repairSource,undefined);
  }
});

test('production refresh reads the bounded workspace source and verifies the bytes before exposing it',async t=>{
  const dir=await mkdtemp(join(tmpdir(),'hld-source-'));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  const path=join(dir,'image.c');
  await writeFile(path,fixture.content);
  const mode=(await stat(path)).mode;
  const version='file:'+createHash('sha256').update(String(mode)).update(fixture.content).digest('hex');
  const {task,policy}=replaySourceCutoff(),s=task.state,r=s.evidence.E233;
  s.dependencies['image.c']=s.artifacts['image.c'].current=r.dependenciesBefore['image.c']=r.dependenciesAfter['image.c']=version;
  delete s.repairSource;
  await refreshRepairSource(dir,s);
  assert.equal(task.panel(policy).result.repair_source.version,version);
  assert.equal(s.repairSource.excerpt,sourceExcerpt(repairSourceTarget(s),Buffer.from(fixture.content)).excerpt);
  await writeFile(path,'changed since measurement');
  delete s.repairSource;
  await refreshRepairSource(dir,s);
  assert.equal(s.repairSource,undefined);
});
