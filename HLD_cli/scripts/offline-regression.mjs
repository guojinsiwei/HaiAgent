// Compare inherited suites under identical local dependencies and environment.
import {readFile,readdir,writeFile,mkdir} from 'node:fs/promises';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root=path.resolve(fileURLToPath(new URL('../',import.meta.url)));
const baseline=path.join(root,'.runtime/historical-baseline');
const repaired=process.argv.includes('--repaired');
const output=path.join(root,'verification',repaired?'offline-repair-20261202':'offline-audit-20261202');await mkdir(output,{recursive:true});
const sharedEnv={...process.env,HLD_PAID_HOOK:'0',HLD_CLI_CRITIC:'0',HLD_COMPACT_ROLES:'0'};
const result={method:'Original broad suites, candidate flags off except explicit targeted hook tests. Fault-injection audit separately runs new candidate flags on.',node:process.version};
for(const [name,folder] of [['baseline',baseline],['candidate',root]]){
 const tests=(await readdir(path.join(folder,'tests'))).filter(n=>n.endsWith('.test.mjs')).sort().map(n=>path.join(folder,'tests',n));
 let log,r;
 if(process.argv.includes('--reanalyse')||repaired&&name==='baseline'){
  const saved=repaired&&name==='baseline'?path.join(root,'verification/offline-audit-20261202/baseline-suite.txt'):path.join(output,name+'-suite.txt');
  log=await readFile(saved,'utf8');
  if(repaired&&name==='baseline')await writeFile(path.join(output,name+'-suite.txt'),log);
  r={status:/ℹ fail [1-9]/.test(log)?1:0};
 }else{
  r=spawnSync(process.execPath,['--test','--test-reporter=spec',...tests],{cwd:folder,env:sharedEnv,encoding:'utf8',timeout:180000,maxBuffer:12*1024*1024});
  log=(r.stdout??'')+'\n'+(r.stderr??'');await writeFile(path.join(output,name+'-suite.txt'),log);
 }
 const failures=log.split(/\r?\n/).filter(s=>s.startsWith('✖ ')).map(s=>s.replace(/\s+\([\d.]+ms\)$/,'').replaceAll(folder+'\\tests','<tests>').replaceAll(folder+'/tests','<tests>')).filter(s=>s!=='✖ failing tests:');
 result[name]={exit_code:r.status,error:r.error?.message??null,counts:log.match(/ℹ (?:tests|pass|fail|cancelled|skipped) \d+/g),failures:[...new Set(failures)].sort()};
 console.log(name,JSON.stringify({exit_code:r.status,counts:result[name].counts}));
}
result.new_failures=result.candidate.failures.filter(x=>!result.baseline.failures.includes(x));
result.resolved_failures=result.baseline.failures.filter(x=>!result.candidate.failures.includes(x));
await writeFile(path.join(output,'suite-comparison.json'),JSON.stringify(result,null,2));
console.log(JSON.stringify({new_failures:result.new_failures,resolved_failures:result.resolved_failures},null,2));
process.exitCode=result.new_failures.length?1:0;
