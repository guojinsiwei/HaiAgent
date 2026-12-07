// Freeze only after real offline tests and receipt replays pass unchanged source.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,readdirSync,mkdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root=fileURLToPath(new URL('../',import.meta.url));
const work=path.dirname(root.replace(/[\\/]$/,''));
const out=path.join(root,'verification/v7-repair2-20261202');mkdirSync(out,{recursive:true});
const hash=p=>createHash('sha256').update(readFileSync(p)).digest('hex');
const sources=()=>Object.fromEntries(readdirSync(path.join(root,'src')).filter(f=>f.endsWith('.mjs')).sort().map(f=>[f,hash(path.join(root,'src',f))]));
const sourceHashes=sources(),runs=[];
const scriptHashes={'restore-checkpoint.mjs':hash(path.join(root,'scripts/restore-checkpoint.mjs'))};
const env={...process.env,HLD_PAID_HOOK:'0',HLD_CLI_CRITIC:'0',HLD_COMPACT_ROLES:'0',PYTHONUTF8:'1'};
env.PATH=path.join(work,'projects/gui-methods-3x80-20261026/.venv/Scripts')+path.delimiter+env.PATH;
const gate={passed:false,started:new Date().toISOString(),sourceHashes,scriptHashes,model_calls:0,historical_commands_executed:0,runs};
const save=()=>writeFileSync(path.join(out,'offline-gate.json'),JSON.stringify(gate,null,2));save();
function run(label,args){
 const r=spawnSync(process.execPath,args,{cwd:root,env,encoding:'utf8',timeout:240000,maxBuffer:16*1024*1024});
 const file=label+'.txt';writeFileSync(path.join(out,file),(r.stdout??'')+'\n'+(r.stderr??''));
 const row={label,exit:r.status,signal:r.signal,error:r.error?.message,log:file,sha256:hash(path.join(out,file))};runs.push(row);save();
 console.log(JSON.stringify(row));assert.equal(r.status,0,label+' failed: '+r.error?.message);return r.stdout;
}
try{
 const tests=readdirSync(path.join(root,'tests')).filter(f=>f.endsWith('.test.mjs')).sort().map(f=>'tests/'+f);
 const tap=run('offline-full-suite',['--loader','./scripts/offline-dependency-loader.mjs','--test','--test-reporter=tap',...tests]);
 const count=k=>Number(tap.match(new RegExp('^# '+k+' (\\d+)$','m'))?.[1]);
 gate.tests={total:count('tests'),passed:count('pass'),failed:count('fail'),skipped:count('skipped'),skips:tap.split('\n').filter(l=>/ # SKIP/.test(l))};
 assert.ok(gate.tests.total>=420);assert.equal(gate.tests.failed,0);assert.ok(gate.tests.skipped<=2);save();
 run('offline-all-trajectories',['scripts/replay-v7-all-trajectories.mjs']);
 const replay=JSON.parse(readFileSync(path.join(out,'all-trajectory-replay.json')));
 assert.equal(replay.trial_count,29);assert.equal(replay.changed_actions_blocked,0);assert.equal(replay.public_checks_blocked,0);
 assert.ok(Object.values(replay.integration).every(Boolean));
 gate.replay={trials:29,allowed:replay.total_allowed,blocked:replay.total_blocked,changed_actions_blocked:0,public_checks_blocked:0};
 run('offline-context',['verification/v7-repair2-20261202/replay-context.mjs']);
 const context=JSON.parse(readFileSync(path.join(out,'context-replay.json')));
 assert.equal(context.rows.length,5);assert.ok(context.rows.every(r=>r.fits_budget&&r.original_task_unchanged&&r.evidence.length>0));
 gate.context={cases:context.rows.length,max_chars:Math.max(...context.rows.map(r=>r.chars)),all_have_evidence:true};
 run('offline-paid-prepare',['scripts/paid-check-repair2.mjs','--prepare-only']);
 assert.deepEqual(sources(),sourceHashes,'Source changed while offline validation ran');
 for(const [name,value] of Object.entries(scriptHashes))assert.equal(hash(path.join(root,'scripts',name)),value);
 gate.passed=true;gate.finished=new Date().toISOString();save();console.log(JSON.stringify({passed:true,tests:gate.tests,replay:gate.replay,context:gate.context}));
}catch(e){gate.error=e.stack;gate.finished=new Date().toISOString();save();console.error(e);process.exitCode=1;}
