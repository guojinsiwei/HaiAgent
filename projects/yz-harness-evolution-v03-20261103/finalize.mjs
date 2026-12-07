import fs from 'node:fs';import path from 'node:path';import assert from 'node:assert/strict';
import {root,sourceLock} from './cli.mjs';
const read=p=>JSON.parse(fs.readFileSync(path.join(root,p)));
const lock=sourceLock(path.join(root,'yz_source'));
const original=sourceLock(path.resolve(root,'../yz-harness-evolution-v02-20261103/real-test-20261103/baseline-evidence/baseline/yz_source'));
const audit=read('artifacts/frozen-context-audit-release/results.json');assert.equal(audit.source_lock.sha256,lock.sha256);assert.equal(audit.all_passed,true);
const old=new Map(original.files.map(f=>[f.path,f.sha256]));
const changed=lock.files.filter(f=>old.get(f.path)!==f.sha256).map(f=>f.path);
assert.equal(fs.existsSync(path.join(root,'yz_source/src/evolution-policy.mjs')),false);
const native=fs.readFileSync(path.join(root,'artifacts/native-final2.log'),'utf8');assert.match(native,/tests 168/);assert.match(native,/fail 0/);
const status={version:'0.3.0',date:'2026-11-03',status:'implemented_local_validation_passed_real_model_validation_pending',
 baseline:'frozen production YZ 0.6.1',baseline_source_sha256:original.sha256,runtime_source_sha256:lock.sha256,
 changed_files:changed,scheduling_candidate_withdrawn:true,default_mode:'shadow',formal_deployment:false,
 scope:'Task-local learned memory ranking and structured information presentation; no cross-task policy transfer',
 tests:{native_and_runtime:168,config:2,python_bridge:1,total:171,failed:0},
 real_frozen_audit:{fixtures:32,context_comparisons:160,modes:['off','shadow','untrained_enforce'],passed:true},
 model_calls:0,gui_actions:0,cost_cny:0,quality_or_cost_improvement_proven:false,
 limitations:['Learned changes tested with synthetic production-protocol sequences, not fresh real model calls.',
 'Real frozen audit covers equivalence before learning; it does not measure post-learning benefit.',
 'Protected records may cause soft context-budget overflow.',
 'Windows bridge test uses import-only fcntl stub that throws if accounting lock is attempted. Actual Python/Node RPC is exercised.']};
fs.writeFileSync(path.join(root,'artifacts/release-lock.json'),JSON.stringify(lock,null,2));
fs.writeFileSync(path.join(root,'artifacts/STATUS.json'),JSON.stringify(status,null,2));console.log(JSON.stringify(status,null,2));
