import path from 'node:path';
import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {diagnose,propose,sourceLock,read,write,hash,freezeCuts,replay,promotionDecision,registryUpdate,verifyCandidate} from './evolution.mjs';
import {diagnoseFrozenCuts,proposeObserved,observedPolicy} from './observed-evolution.mjs';
const root=path.dirname(fileURLToPath(import.meta.url)),runtime=path.join(root,'yz_source');
const [command,...args]=process.argv.slice(2),opts={};
for(let i=0;i<args.length;i+=2){if(!args[i]?.startsWith('--')||args[i+1]===undefined)throw Error('use --name value');opts[args[i].slice(2)]=args[i+1];}
const required=k=>{if(!opts[k])throw Error(`--${k} required`);return opts[k];};
const emit=x=>process.stdout.write(JSON.stringify(x,null,2)+'\n');
try {
  if(command==='diagnose'){
    const result=diagnose(required('traces'));write(required('out'),result);emit(result.totals);
  } else if(command==='cycle'){
    const out=path.resolve(required('out'));if(fs.existsSync(out))throw Error('cycle output must be fresh');
    const lock=sourceLock(runtime);
    const diagnosis=opts.cuts?diagnoseFrozenCuts(opts.cuts,runtime):diagnose(required('traces'));
    const candidates=proposeObserved(diagnosis,lock.sha256);
    write(path.join(out,'diagnosis.json'),diagnosis);write(path.join(out,'source-lock.json'),lock);
    for(const c of candidates)write(path.join(out,'candidates',c.id+'.json'),c);
    // Shadow enrollment only; activation requires external real paired validation.
    if(candidates.length)registryUpdate(path.join(out,'registry.json'),candidates[0],'shadow');
    else write(path.join(out,'registry.json'),{schema_version:1,active:null,shadow:null,history:[]});
    const result={status:candidates.length?'shadow_candidate_ready':'abstained_no_supported_hypothesis',
      candidates:candidates.map(c=>({id:c.id,coverage:c.coverage})),active:null,model_calls:0,
      next:'Collect exact production shadow cuts; freeze normal/problem development and holdout tasks before evaluating candidates.'};
    write(path.join(out,'cycle-result.json'),result);emit(result);
  } else if(command==='prepare-probe'){
    const base=read(required('base-config')),out=path.resolve(required('out'));
    if(fs.existsSync(out))throw Error('fresh config destination required');
    const policy=observedPolicy(base.benchmark);
    write(out,{...base,evolution_policy:policy,evolution_mode:'shadow',capture_evolution_cuts:true,
      evolution_source_sha256:sourceLock(runtime).sha256});
    emit({written:out,mode:'shadow',purpose:'collect exact cuts for hypothesis selection',starts_tasks:false});
  } else if(command==='freeze'){
    emit(freezeCuts(read(required('inputs')),required('out')));
  } else if(command==='replay'){
    const result=replay(required('manifest'),read(required('candidate')),runtime);write(required('out'),result);emit({passed:result.passed,rows:result.rows.length,promotable:false,model_calls:0});
  } else if(command==='promote'){
    const candidate=read(required('candidate'));verifyCandidate(candidate,runtime);
    const offline=read(required('offline')),validationPath=required('validation');
    // Rerun local schedule checks; never trust an edited offline summary.
    const recomputed=replay(required('manifest'),candidate,runtime);
    if(hash(recomputed)!==hash(offline))throw Error('offline report does not match fresh replay');
    const decision=promotionDecision(candidate,recomputed,read(validationPath),path.dirname(path.resolve(validationPath)));
    write(required('out'),decision);
    if(decision.accepted)registryUpdate(required('registry'),candidate,'promote',decision);
    emit(decision);if(!decision.accepted)process.exitCode=2;
  } else if(command==='rollback'){
    emit(registryUpdate(required('registry'),null,'rollback',{reason:required('reason')}));
  } else if(command==='export-config'){
    const registry=read(required('registry')),mode=opts.mode??'shadow';
    if(!['shadow','enforce'].includes(mode))throw Error('invalid mode');
    const selection=mode==='shadow'?registry.shadow:registry.active;
    if(!selection)throw Error('no policy registered for requested mode');
    const candidate=read(required('candidate'));verifyCandidate(candidate,runtime);
    if(candidate.id!==selection.candidate_id||candidate.policy_hash!==selection.policy_hash)throw Error('registry mismatch');
    const base=read(required('base-config'));
    if(!candidate.policy.scope.benchmarks.includes(base.benchmark))throw Error('benchmark outside selected scope');
    const out=path.resolve(required('out'));if(fs.existsSync(out)||out===path.resolve(opts['base-config']))throw Error('fresh config destination required');
    write(out,{...base,evolution_policy:candidate.policy,evolution_mode:mode,capture_evolution_cuts:true,evolution_source_sha256:candidate.base_source_sha256});
    emit({written:out,mode,starts_tasks:false});
  } else if(command==='demo'){
    const {demo}=await import('./repair-demo.mjs');emit(await demo(path.resolve(required('out'))));
  } else {
    emit({commands:['cycle --traces DIR --out NEW_DIR (legacy diagnostic; abstains without exact cuts)',
      'cycle --cuts FROZEN_MANIFEST --out NEW_DIR','prepare-probe --base-config FILE --out NEW_FILE',
      'diagnose --traces DIR --out FILE',
      'freeze --inputs LIST_JSON --out NEW_DIR','replay --manifest FILE --candidate FILE --out FILE',
      'promote --candidate FILE --offline FILE --manifest FILE --validation FILE --registry FILE --out FILE',
      'export-config --registry FILE --candidate FILE --base-config FILE --mode shadow --out NEW_FILE',
      'rollback --registry FILE --reason TEXT','demo --out NEW_DIR']});
  }
}catch(error){process.stderr.write(error.message+'\n');process.exitCode=1;}
