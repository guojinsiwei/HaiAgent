import test from 'node:test';
import assert from 'node:assert/strict';
import {focusReview} from './window82.mjs';

function fixture(statement,check) {
  const code=Array.from({length:84},(_,i)=>String(i+101)+': '+(i===40?statement:
    i===3?'Warning: previous check unresolved':i===39?'nearby_before()':i===41?'nearby_after()':
    'an unrelated statement goes here'));
  const stdout=['<path>/testbed/lib/source.py</path>','<type>file</type>','<content>',...code,
    '', '(Showing lines 101-184 of 500.)','</content>'].join('\n');
  const read={id:'E9',tool:'read',complete:true,executed:true,nativeToolError:false,
    semanticRoute:'D1',before:'snapshot',after:'snapshot',stdout,stderr:'retain this diagnostic'};
  const brief={...read,stdout:stdout.slice(0,680)+'\n[display omitted]\n'+stdout.slice(-680)};
  const trial={tool:'read',locator:'lib/source.py',check,support:'active interpretation',refute:'alternative'};
  const payload={stage:'route_review',original_task:'unchanged requirement',trigger:{r7:{observation:'E9',trial}},
    evidence:{E9:brief,E10:{id:'E10',failureObserved:true,stdout:'Error: do not remove'}}};
  return [payload,{E9:read}];
}

for(const [description,statement,check] of [
  ['branch test','if not self._do_transform:','compare the transform skip and apply paths'],
  ['registration','shim = make_public_adapter(validator)','look for the make_public_adapter registration'],
  ['test method','def test_local_capture(self):','inspect Suite.test_local_capture'],
  ['predicate','if bucket.encryption != encryption:','check whether encryption affects copy behavior']
]){
  test(description+' survives projection with neighbors and diagnostics',()=>{
    const [payload,evidence]=fixture(statement,check);
    const snapshot=JSON.stringify([payload,evidence]);
    const out=focusReview(payload,evidence), row=out.evidence.E9;
    assert.equal(JSON.stringify([payload,evidence]),snapshot);
    assert.equal(out.original_task,payload.original_task);
    assert.equal(out.evidence.E10,payload.evidence.E10);
    assert.equal(row.stderr,evidence.E9.stderr);
    assert.ok(row.stdout.includes(statement) && row.stdout.includes('nearby_before()') &&
      row.stdout.includes('nearby_after()') && row.stdout.includes('Warning:') &&
      row.stdout.includes('<path>/testbed/lib/source.py</path>') && row.stdout.includes('omitted'));
    assert.ok(row.stdout.length<=payload.evidence.E9.stdout.length+400);
  });
}

test('unrelated stages, stale or failed receipts and absent observations are untouched',()=>{
  const [p,e]=fixture('target_member()','target_member');
  for(const r of [{role:'critic'},{stage:'initial_plan'},{trigger:{}},{trigger:{r7:{observation:'E8'}}}]){
    const other={...p,...r};
    assert.equal(focusReview(other,e),other);
  }
  for(const r of [{after:'new'},{semanticRoute:'D2'},{id:'E7'},{failureObserved:true},
    {tool:'bash'},{nativeToolError:true},{complete:false},{executed:false},{aborted:true}]){
    assert.equal(focusReview(p,{E9:{...e.E9,...r}}),p);
  }
  assert.equal(focusReview(p),p);
});
