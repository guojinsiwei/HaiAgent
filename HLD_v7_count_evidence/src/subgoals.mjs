import { actionKey, commandIdentity, stable } from './policy.mjs';
import { relativeTarget, nonempty, knownDependency } from './memory.mjs';
import {verificationMatches} from './verification-identity.mjs';
import {boundedDistinctRecordValues} from './csv-measurement.mjs';
import {clip} from './terminal.mjs';
import {publicInputBasis} from './public-input-basis.mjs';
const key = args => actionKey({ name: 'bash', arguments: args });
const updateFields = ['title','acceptance','depends_on','targets','verification'];

const smallCounts='zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(' ');
const countWords='(?:\\d+|'+smallCounts.join('|')+')';
const countPhrase=new RegExp('\\b('+countWords+')[ \\t]+(?:total[ \\t]+)?(?:(unique|distinct)[ \\t]+)?([a-z]+)\\b','giu');
const implicitEntities=/^(?:edges?|nodes?|vertices|links?|pairs?|keys?|entities|items?|identifiers?)$/u;
function countClaims(text,expected) {
  const matches=[];
  for(const m of text.matchAll(countPhrase)) {
    const number=/^\d+$/.test(m[1])?Number(m[1]):smallCounts.indexOf(m[1].toLowerCase());
    const unit=m[3].toLowerCase();
    if(number!==expected || !(implicitEntities.test(unit)||m[2]&&/^(?:records?|rows?|tuples?|items?)$/u.test(unit)))continue;
    const prefix=text.slice(0,m.index).split(/[.;!\n]/u).at(-1);
    if(/\b(?:not|never|except|at least|at most|no more than|no fewer than|more than|fewer than|less than|about|around|approximately|up to)\b[^,]*$/iu.test(prefix))continue;
    if(/(?:[<>≈~-]|\d\s*(?:to|or))\s*$/iu.test(prefix))continue;
    matches.push({unit,phrase:m[0],index:m.index});
  }
  return matches;
}
export function publicDeclaredEntityCount(text,expected,entity) {
  return typeof text==='string' && countClaims(text,expected).some(m=>m.unit===entity);
}
function countRequirement(item, proof,workspace) {
  const args=item.definition.verification?.arguments;
  const a=csvRowAssertion(args,item.definition.targets);
  if(!a||!proof?.dependencies?.[a.source])return null;
  const text=item.definition.acceptance;
  if(/\b(?:parallel edges|multigraph|(?:duplicates?|repeated records) (?:are )?(?:allowed|permitted|count))\b/iu.test(text))return null;
  const claims=countClaims(text,a.declared_row_count);
  if(claims.length!==1)return null;
  const {unit,phrase,index}=claims[0];
  // Only the expressly requested count of distinct complete rows is fully
  // determined by this measurement. Entity identity and compound criteria
  // can also require column-specific keys, direction or other properties.
  const simplePrefix=/^(?:(?:the\s+)?(?:CSV|table|file)|[\w.-]+\.csv)?\s*(?:(?:must\s+)?(?:contains?|has|have))?\s*(?:exactly)?$/iu;
  const countOnly=simplePrefix.test(text.slice(0,index).trim()) && /^(?:unique|distinct) (?:rows?|records?|tuples?)$/iu.test(phrase.replace(new RegExp('^'+countWords+'\\s+(?:total\\s+)?','iu'),'')) &&
    /^[.!]?$/u.test(text.slice(index+phrase.length).trim());
  const cd=/^cd\s+(\/[\w./-]+)\s*&&\s*/u.exec(args.command);
  const normalize=s=>s?.replaceAll('\\','/').replace(/\/+$/u,'');
  const bound=(!cd||normalize(cd[1])===normalize(workspace))&&
    (!args.workdir||args.workdir==='.'||normalize(args.workdir)===normalize(workspace));
  return {source:a.source,expected:a.declared_row_count,entity:unit,status:bound?'unverified':'unavailable',
    ...(!bound?{limitation:'The native check did not resolve this file in the recorded workspace.'}:{}),count_only:countOnly};
}
function countKey(entity,columns) {
  if(/^(?:rows?|records?|tuples?)$/u.test(entity))return true;
  const names=columns.map(c=>c.toLowerCase()).sort().join(',');
  if(/^(?:edges?|links?|pairs?)$/u.test(entity))return ['from,to','source,target','dst,src'].includes(names);
  if(columns.length!==1)return false;
  const singular=entity.replace(/ies$/u,'y').replace(/s$/u,'');
  return names===singular||names===singular+'_id';
}

// Describe one literal assertion in a flat inline checker. Never run the
// checker, infer branch execution, or infer completeness of other evidence.
function csvRowAssertion(callArgs, targets) {
  const command=callArgs?.command;
  if(typeof command!=='string'||command.length>4000||callArgs.env||callArgs.run_in_background)return null;
  const invocation=command.replace(/^cd\s+\/[\w./-]+\s*&&\s*/u,'');
  const [kind,exe,args]=commandIdentity(invocation);
  if(kind!=='literal'||!/^python(?:3(?:\.\d+)?)?$/u.test(exe)||args.length!==2||args[0]!=='-c')return null;
  const [imports,read,...body]=args[1].split(';').map(s=>s.trim());
  const module=/^import pandas as ([A-Za-z_]\w*)$/u.exec(imports)?.[1];
  const source=/^([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\.read_csv\(\s*(['"])([\w./-]+)\3\s*\)$/u.exec(read??'');
  if(!module||module!==source?.[2]||module===source[1]||[module,source[1]].some(name=>['len','list','set','print'].includes(name))||
    !targets.includes(source[4]))return null;
  const frame=source[1];
  // Mask only simple string literals. Complex quoting, blocks, mutation and
  // additional data loads fall outside this narrowly supported checker shape.
  const masked=body.map(s=>s.replace(/'[^'";\\\n]*'|"[^'";\\\n]*"/gu,'@'));
  if(masked.some(s=>/['"#:]/u.test(s)||/(?<![=!<>])=(?!=)/u.test(s)))return null;
  const count=new RegExp('^assert\\s+len\\(\\s*'+frame+'\\s*\\)\\s*==\\s*(0|[1-9]\\d{0,8})$','u');
  const index=masked.findIndex(s=>count.test(s));
  if(index<0)return null;
  const schema=new RegExp('^assert\\s+list\\('+frame+'\\.columns\\)\\s*==\\s*\\[\\s*@(?:\\s*,\\s*@)*\\s*\\]$','u');
  if(!masked.slice(0,index).every(s=>schema.test(s)))return null;
  const column=frame+'\\[\\s*@\\s*\\]';
  const comparison=new RegExp('^assert\\s+(?:not\\s+)?\\(\\s*'+column+'\\s*(?:==|!=|<=|>=|<|>)\\s*(?:@|[0-9]+)\\s*\\)\\.(?:any|all)\\(\\)$','u');
  const membership=new RegExp('^assert\\s+@\\s+in\\s+set\\('+column+'\\)$','u');
  if(!masked.slice(index+1).every(s=>schema.test(s)||comparison.test(s)||membership.test(s)||/^print\(\s*@\s*\)$/u.test(s)))return null;
  return {source:source[4],declared_row_count:Number(count.exec(masked[index])[1]),
    scope:'This assertion counts CSV rows, including duplicates. A distinct-item count needs separate evidence of uniqueness.'};
}
export function substantiveSilentCheck(args) {
  const identity=commandIdentity(args?.command??'');if(identity[0]!=='literal')return false;
  const executable=identity[1].split('/').at(-1),argv=identity[2];
  if(argv.some(value=>['--help','-h','--version','-V','--collect-only','--collectonly','--co','--list-tests','--list','--listTests','--showConfig','--fixtures','--fixtures-per-test','--setup-plan','--dry-run','--no-run'].includes(value)))return false;
  if(executable==='make'&&argv.some(value=>/^-[^-]*[nq]/u.test(value)||['--just-print','--recon','--question'].includes(value)))return false;
  if(executable==='ctest'&&argv.some(value=>/^-[^-]*N/u.test(value)||/^--show-only(?:=|$)/u.test(value)))return false;
  if(executable==='go'&&argv.some(value=>/^-{1,2}list(?:=|$)/u.test(value)||['-n','-c'].includes(value)))return false;
  if(['pytest','py.test','ctest'].includes(executable))return true;
  if(/^python[\d.]*$/u.test(executable)) {
    const rest=[...argv];
    while(rest.length&&/^-[BuEIs]+$/u.test(rest[0]))rest.shift();
    if(rest[0]==='-m'&&['doctest','unittest','pytest'].includes(rest[1]))return rest[1]!=='doctest'||
      !rest.slice(2).some(value=>value==='SKIP'||value==='-oSKIP'||value==='--option=SKIP')&&rest.slice(2).some(value=>!value.startsWith('-'));
  }
  if(executable==='node'&&argv.includes('--test'))return true;
  if(['npm','pnpm','yarn','cargo','go','make'].includes(executable)&&argv[0]==='test')return true;
  return false;
}
function definition(raw) {
  if (!raw || !/^G[1-9]\d{0,2}$/u.test(raw.id) || !nonempty(raw.title) || !nonempty(raw.acceptance)) throw new Error('subgoal needs stable G ID, title and public acceptance criterion');
  if (!Array.isArray(raw.depends_on) || !Array.isArray(raw.targets)) throw new Error('subgoal needs dependency and target arrays');
  // A useful plan can precede discovering the exact public verification command.
  // Until that command is registered, no observation can mark the goal passed.
  if (raw.verification != null) {
    const verification=raw.verification;
    if (!nonempty(verification.arguments?.command) || !Array.isArray(verification.stdout_contains) || verification.stdout_contains.some(x => !nonempty(x))) throw new Error('declare an executable public check and output assertions, or explicit exit_code:0 for a recognized silent substantive test');
    if (verification.exit_code!==undefined&&verification.exit_code!==0)throw new Error('subgoal verification must require exit_code:0');
    if (/^(?:echo|true|printf|:)(?:\s|$)/u.test(verification.arguments.command.trim())) throw new Error('a trivial marker is not a verification');
    if (!verification.stdout_contains.length&&(verification.exit_code!==0||!substantiveSilentCheck(verification.arguments)))throw new Error('empty output assertions require explicit exit_code:0 and a recognized substantive public test, not a generic zero-exit command');
  }
  return { ...structuredClone(raw), targets: [...new Set(raw.targets.map(relativeTarget))] };
}
export class Subgoals {
  constructor(state,workspace,publicTask=()=>'',inputHistory=()=>({})) {
    this.publicTask=publicTask;
    this.inputHistory=inputHistory;
    this.workspace=workspace;
    this.state = state ?? { items: {}, active: null, notices: [] };
    for (const item of Object.values(this.state.items)) {
      const legacy=item.revision===undefined;item.revision??=1;item.history??=[];
      if(legacy&&item.proof&&item.proof.revision===undefined)item.proof.revision=1;
      // Re-measure exact current bytes after a restore. Earlier releases
      // promoted the row assertion to a whole-goal proof at this point.
      const prior=item.partialCheck??(item.status==='check_passed'?item.proof:null);
      if(prior && prior.revision===item.revision && !['blocked','deferred'].includes(item.status)) {
        const requirement=countRequirement(item,prior,this.workspace);
        if(requirement) {
          item.partialCheck={...prior,count:requirement};item.proof=null;
          item.status='needs_work';item.reason='distinct_count_unverified';
        }
      }
      // A measured counterexample belongs to the artifact, independently of
      // later checker edits. Recheck its bytes on restore before using it.
      const conflict=item.countConflict;
      if(conflict) {
        const requirement=conflict.definition && countRequirement({definition:conflict.definition},conflict,this.workspace);
        if(requirement) {
          conflict.count=requirement;
          if(item.definition.targets.includes(requirement.source)&&publicDeclaredEntityCount(item.definition.acceptance,requirement.expected,requirement.entity)) {
            item.proof=null;item.status='needs_work';item.reason='distinct_count_unverified';
          }
        } else delete item.countConflict;
      }
    }
    if(state && Object.values(this.state.items).some(item=>item.partialCheck||item.countConflict)) {
      this.invalidateDependents(); this.advanceFocus();
    }
  }
  admit(metadata) {
    const warnings=[],accepted=[];
    if(metadata.subgoal_plan!==undefined&&!Array.isArray(metadata.subgoal_plan))throw new Error('subgoal_plan must be an array');
    for(const raw of metadata.subgoal_plan??[]) {
      let value;
      try{value=definition(raw);}catch(error){
        // A bad checker must not erase a sound goal. Never repair its command.
        try{value=definition({...raw,verification:undefined});warnings.push({id:raw.id,field:'verification',reason:error.message});}
        catch{this.state.drafts??=[];this.state.drafts.push({value:raw,reason:error.message});warnings.push({id:raw?.id,field:'definition',reason:error.message});continue;}
      }
      const old=this.state.items[value.id];
      if(old&&stable(old.definition)!==stable(value)){warnings.push({id:value.id,reason:'use explicit subgoal_update to change an existing goal'});continue;}
      this.state.items[value.id]??={definition:value,revision:1,history:[],status:'pending',checks:0,proof:null,lastEvidence:null};accepted.push(value.id);
    }
    if(metadata.subgoal_update) {
      const u=metadata.subgoal_update,item=this.state.items[u.id];
      try{
        if(!item||!nonempty(u.reason))throw new Error('update needs a known goal and reason');
        if(u.expected_revision!==undefined&&u.expected_revision!==item.revision)throw new Error('stale subgoal revision');
        if(u.status!==undefined&&!['pending','blocked','deferred'].includes(u.status))throw new Error('model cannot self-declare a passing goal');
        const patch=Object.fromEntries(updateFields.filter(k=>Object.hasOwn(u,k)).map(k=>[k,u[k]]));
        if(!Object.keys(patch).length&&u.status===undefined)throw new Error('update needs a definition or status change');
        let value;
        try{value=definition({...item.definition,...patch});}catch(error){
          if(!Object.hasOwn(patch,'verification'))throw error;
          value=definition({...item.definition,...patch,verification:undefined});warnings.push({id:u.id,field:'verification',reason:error.message});
        }
        if(stable(value)!==stable(item.definition)) {
          item.history.push({revision:item.revision,definition:item.definition,proof:item.proof,reason:u.reason});
          item.definition=value;item.revision++;item.proof=null;delete item.partialCheck;item.status=u.status??'pending';
        }else if(u.status){item.status=u.status;item.proof=null;delete item.partialCheck;}
        accepted.push(u.id);
      }catch(error){warnings.push({id:u.id,field:'update',reason:error.message});}
    }
    const resolved=new Map();
    const problem=(id,stack=new Set())=>{
      if(resolved.has(id))return resolved.get(id);
      const item=this.state.items[id];if(!item)return 'missing_prerequisite';
      if(stack.has(id))return 'dependency_cycle';
      for(const dependency of item.definition.depends_on){const result=problem(dependency,new Set([...stack,id]));if(result){resolved.set(id,result);return result;}}
      resolved.set(id,null);return null;
    };
    for(const [id,item] of Object.entries(this.state.items)) {
      item.dependencyProblem=problem(id);
      if(item.dependencyProblem&&item.status==='check_passed'){item.status='needs_recheck';item.proof=null;}
    }
    if(metadata.subgoal_id&&this.state.items[metadata.subgoal_id])this.state.active=metadata.subgoal_id;
    if(!Object.keys(this.state.items).length)this.state.rootGoal={id:'TASK_ROOT',status:'plan_missing',acceptance:'Original public task; not a verified decomposition'};
    else delete this.state.rootGoal;
    this.state.notices=warnings.map(x=>`${x.id??'draft'}: ${x.reason}`);this.invalidateDependents();this.advanceFocus();
    return warnings.length?{status:'partial',accepted,warnings,known_goal_ids:Object.keys(this.state.items),active:this.state.active}:'accepted';
  }
  define(metadata) {
    // Atomic, optional sidecar: caller reports mistakes but never rejects an executable.
    const copy = structuredClone(this.state), plan = metadata.subgoal_plan ?? [];
    if (!Array.isArray(plan)) throw new Error('subgoal definitions must be an array');
    for (const raw of plan) {
      const value = definition(raw);
      if (copy.items[raw.id] && stable(copy.items[raw.id].definition) !== stable(value)) throw new Error('existing subgoal definition is immutable through subgoal_plan; use explicit subgoal_update with a reason');
      copy.items[raw.id] ??= { definition: value, revision: 1, history: [], status: 'pending', checks: 0, proof: null, lastEvidence: null };
    }
    if (metadata.subgoal_update) {
      const u = metadata.subgoal_update, item = copy.items[u.id];
      if (!item || !nonempty(u.reason) || (u.status !== undefined && !['pending','blocked','deferred'].includes(u.status))) throw new Error('model may not mark a goal passed; updates need a known goal and reason');
      if (u.expected_revision !== undefined && u.expected_revision !== item.revision) throw new Error('stale subgoal revision; inspect the current definition before updating');
      const patch = Object.fromEntries(updateFields.filter(field => Object.hasOwn(u,field)).map(field => [field,u[field]]));
      if (!Object.keys(patch).length && u.status === undefined) throw new Error('subgoal update needs a definition change or pending/blocked/deferred status');
      const value = definition({ ...item.definition, ...patch });
      if (stable(value) !== stable(item.definition)) {
        item.history.push({ revision: item.revision, definition: item.definition, status: item.status, proof: item.proof, reason: u.reason });
        item.definition = value; item.revision++; item.status = u.status ?? 'pending'; item.proof = null; delete item.partialCheck;
      } else if (u.status !== undefined) { item.status = u.status; item.proof = null; delete item.partialCheck; }
      item.reason = u.reason;
    }
    const visited = new Set(), visiting = new Set();
    const visit = id => {
      if (!copy.items[id]) throw new Error('unknown prerequisite');
      if (visiting.has(id)) throw new Error('cyclic subgoal graph');
      if (visited.has(id)) return;
      visiting.add(id); for (const d of copy.items[id].definition.depends_on) visit(d);
      visiting.delete(id); visited.add(id);
    };
    Object.keys(copy.items).forEach(visit);
    if (metadata.subgoal_id !== undefined) {
      if (!copy.items[metadata.subgoal_id]) throw new Error('unknown focused goal');
      copy.active = metadata.subgoal_id;
    }
    copy.notices = []; this.state = copy; this.invalidateDependents(); this.advanceFocus();
  }
  targets() { return [...new Set(Object.values(this.state.items).flatMap(x => x.countConflict?[...x.definition.targets,x.countConflict.count.source]:x.definition.targets))]; }
  focusVersion() {
    const id=this.state.active;
    return id && this.state.items[id] ? id+'@'+this.state.items[id].revision : null;
  }
  currentProofs(evidenceId) {
    return Object.entries(this.state.items).flatMap(([goal_id,item])=>{
      const p=item.proof;
      if(item.status!=='check_passed'||!p||p.revision!==item.revision||evidenceId&&p.evidence!==evidenceId)return [];
      return [{goal_id,revision:p.revision,evidence_id:p.evidence,targets:{...p.dependencies}}];
    });
  }
  countObligations(status) {
    return Object.entries(this.state.items).flatMap(([goal_id,item])=>{
      const p=item.countConflict??item.partialCheck??item.proof,c=p?.count;
      if(!c||(status&&c.status!==status)||(!item.countConflict&&p.revision!==item.revision))return [];
      const values=c.status==='confirmed'&&!c.count_only&&item.status!=='check_passed'&&c.recordValues;
      const basis=c.status==='confirmed'&&!c.count_only&&item.status!=='check_passed'
        ? publicInputBasis(this.publicTask(),c.source) : null;
      const agreement=basis?{...basis,...this.inputHistory(basis,c.observed?.columns,values)}:null;
      return [{goal_id,revision:item.revision,evidence_id:p.evidence,source:c.source,
        ...(p.revision!==item.revision?{measured_goal_revision:p.revision}:{}),
        fingerprint:p.dependencies[c.source],expected:c.expected,entity:c.entity,status:c.status,
        ...(c.observed??{}),...(c.limitation?{limitation:c.limitation}:{}),
        ...(values?{distinct_record_values:values.map(record=>[...record])}:{}),
        ...(agreement?{unverified_input_agreement:agreement}:{}),
        remaining_criterion:item.status==='check_passed'?null:item.definition.acceptance,
        next_check:item.status==='check_passed'?null:agreement?agreement.test:values?'The listed tuples are observed artifact data in column order. Use them now in a tool call that tests a remaining condition against an independent input, rule or reference. State which result would falsify that condition.':
          c.status==='confirmed'?'Keep the measured count. Select one remaining condition and test it against an independent input, rule, or reference. State an observable that would falsify it. Reprinting the measured table cannot establish correctness.':
          c.status==='contradicted'?'Inspect duplicate records, repair the source artifact, then repeat the measurement.':
          'Measure the number of distinct complete CSV records on this artifact. Only the row count was checked.'}];
    });
  }
  pendingCountMeasurements() {
    return this.countObligations('unverified');
  }
  applyCountMeasurement(request,measurement,currentDependencies) {
    const item=this.state.items[request.goal_id],p=item?.countConflict??item?.partialCheck,c=p?.count;
    if(!c||c.status!=='unverified'||item.revision!==request.revision||
       p.evidence!==request.evidence_id||c.source!==request.source||c.expected!==request.expected||
       c.entity!==request.entity||p.dependencies[c.source]!==request.fingerprint||
       currentDependencies?.[c.source]!==p.dependencies[c.source]||
       (!item.countConflict&&!item.definition.targets.every(t=>currentDependencies?.[t]===p.dependencies[t])))return false;
    if(measurement===null) {c.status='unavailable';item.reason='distinct_count_unavailable';return true;}
    const {source,fingerprint,rows,distinct_records,columns}=measurement??{};
    if(measurement?.kind!=='csv_record_counts'||source!==c.source||fingerprint!==request.fingerprint||
       !/^file:[a-f0-9]{64}$/u.test(fingerprint)||!Number.isSafeInteger(rows)||rows<0||
       !Number.isSafeInteger(distinct_records)||distinct_records<0||distinct_records>rows||
       !Array.isArray(columns)||!columns.length||!columns.every(name=>typeof name==='string'&&name.trim())||
       new Set(columns).size!==columns.length||(rows>0)!==(distinct_records>0))return false;
    c.observed={rows,distinct_records,columns:[...columns]};
    if(rows!==c.expected||!countKey(c.entity,columns)) {
      c.status='unavailable';
      c.limitation=rows!==c.expected?'The measured row count disagrees with the registered check. Reconcile the file and parser before using either result.':
        'Full-row tuples were measured. The entity identity has not been bound to those columns.';
      item.reason='entity_count_not_attributable';return true;
    }
    c.status=distinct_records===c.expected?'confirmed':'contradicted';
    c.limitation='This measures distinct textual tuples of the named columns. Validity, direction rules and other predicates require separate evidence.';
    item.reason=c.status==='confirmed'?'distinct_count_measured_other_conditions_unverified':'distinct_count_contradicted';
    if(c.status==='contradicted'&&!item.countConflict)
      item.countConflict={...p,definition:item.definition};
    if(c.status==='confirmed'&&item.countConflict) {
      delete item.countConflict;return true;
    }
    if(c.status==='confirmed'&&!c.count_only) {
      const values=boundedDistinctRecordValues(measurement.distinct_record_values,rows,distinct_records,columns);
      if(values)c.recordValues=values;
    }
    if(c.status==='confirmed'&&c.count_only) {
      item.status='check_passed';item.reason='distinct_record_count_verified';item.proof=p;delete item.partialCheck;
    }
    this.invalidateDependents();this.advanceFocus();return true;
  }
  proofScopes() {
    const recent = Object.values(this.state.items)
      .map(item=>({definition:item.definition,proof:item.partialCheck??(item.status==='check_passed'?item.proof:null),revision:item.revision}))
      .filter(item => item.proof && item.proof.revision === item.revision)
      .sort((a,b) => Number(b.proof.evidence.slice(1)) - Number(a.proof.evidence.slice(1)));
    if (!recent.length) return null;
    return {
      requirement_coverage:'unassessed',
      guidance:'Name the measured objects and units. Before relying on this check downstream, give a concrete counterexample if one could pass. Rule it out with independent evidence on this target, or keep the exact condition open. Reuse a sufficient receipt.',
      checks:recent.slice(0,3).map(({definition, proof}) => ({
        goal:definition.id, revision:proof.revision, evidence_id:proof.evidence,
        claimed_criterion:clip(definition.acceptance,280),
        targets:definition.targets.slice(0,3).map(name=>clip(name,100)),
        downstream_goals:Object.values(this.state.items).filter(item=>item.definition.depends_on.includes(definition.id))
          .map(item=>item.definition.id).slice(0,8),
        ...(proof.execution?.csv_row_assertion ? {csv_row_assertion:proof.execution.csv_row_assertion} : {}),
        ...(proof.execution ? {executed_command:proof.execution.command,
          ...(proof.execution.workdir ? {workdir:proof.execution.workdir} : {})}
          : {registered_command:clip(definition.verification?.arguments?.command,400)}),
        matched_stdout:(definition.verification?.stdout_contains??[]).slice(0,3).map(marker=>clip(marker,100))
      })),
      ...(recent.length>3 ? {omitted:recent.length-3, full_ref:'kz_history id=context'} : {})
    };
  }
  unmet(id) { return this.state.items[id].definition.depends_on.filter(d => this.state.items[d]?.status !== 'check_passed'); }
  invalidateDependents() {
    for (let n = 0; n < Object.keys(this.state.items).length; n++) for (const [id,item] of Object.entries(this.state.items))
      if ((item.status === 'check_passed' || item.partialCheck) && this.unmet(id).length) { item.status = 'needs_recheck'; item.reason = 'prerequisite_not_current'; item.proof = null; delete item.partialCheck; }
  }
  sync(dependencies, restored = false) {
    for (const item of Object.values(this.state.items)) {
      const conflict=item.countConflict;
      if(conflict&&(restored||dependencies[conflict.count.source]!==conflict.dependencies[conflict.count.source]))delete item.countConflict;
      if(item.status!=='check_passed'&&!item.partialCheck)continue;
      const proof=item.proof??item.partialCheck;
      if(restored||!proof||proof.revision!==item.revision||item.definition.targets.some(p=>!knownDependency(dependencies[p])||dependencies[p]!==proof.dependencies[p])) {
        item.status='needs_recheck';item.reason=restored?'restored_state_requires_recheck':'target_changed_or_unknown';item.proof=null;delete item.partialCheck;
      }
    }
    this.invalidateDependents(); this.advanceFocus();
  }
  observe(row) {
    const results = [];
    for (const [id,item] of Object.entries(this.state.items)) {
      if (['blocked','deferred'].includes(item.status)) continue;
      if (!item.definition.verification) continue;
      if (!verificationMatches(item.definition.verification.arguments,row)) continue;
      results.push(this.recordCheck(id,row,row.dependenciesAfter));
    }
    this.invalidateDependents(); this.advanceFocus(); return results;
  }
  recordCheck(id,row,currentDependencies) {
    const item = this.state.items[id];
    // Duplicate replay/explicit binding must not reset a completed independent
    // measurement. Ignore a late older observation for this same verifier.
    if(item.lastAssessment===item.revision+':'+item.lastEvidence) {
      const newer=Number(item.lastEvidence?.slice(1))>Number(row.id.slice(1));
      if(newer || item.partialCheck?.evidence===row.id)
        return {id,passed:false,duplicate:!newer,superseded:newer,revision:item.revision,definition:item.definition};
    }
    delete item.partialCheck;
    const stableTargets = item.definition.targets.length>0&&item.definition.targets.every(p => knownDependency(row.dependenciesAfter?.[p]) && row.dependenciesBefore?.[p] === row.dependenciesAfter[p] && currentDependencies?.[p] === row.dependenciesAfter[p]);
    const conflict=item.countConflict, c=conflict?.count;
    const refuted=c&&currentDependencies?.[c.source]===conflict.dependencies[c.source]&&item.definition.targets.includes(c.source)&&
      publicDeclaredEntityCount(item.definition.acceptance,c.expected,c.entity);
    const passed = !refuted&&!item.dependencyProblem&&row.clean===true && row.complete===true && row.executed===true && row.exitCode===0 && !row.nativeToolError && stableTargets && !this.unmet(id).length && item.definition.verification.stdout_contains.every(marker => row.stdout?.includes(marker));
    const assessment = `${item.revision}:${row.id}`;
    item.status = passed ? 'check_passed' : 'needs_work';
    if (item.lastAssessment !== assessment) item.checks++;
    item.lastAssessment = assessment; item.lastEvidence = row.id;
    item.reason = passed ? 'verified_current_execution' : !stableTargets ? 'target_changed_or_unknown' : this.unmet(id).length ? 'prerequisite_not_current' : 'check_not_clean_or_assertion_missing';
    const rowAssertion=passed && csvRowAssertion(row.arguments,item.definition.targets);
    item.proof = passed ? { revision: item.revision, evidence: row.id, scope: row.after, dependencies: Object.fromEntries(item.definition.targets.map(p => [p,row.dependenciesAfter[p]])),
      ...(row.arguments?.command ? {execution:{command:clip(row.arguments.command,400),
        ...(rowAssertion ? {csv_row_assertion:rowAssertion} : {}),
        ...(row.arguments.workdir ? {workdir:clip(row.arguments.workdir,160)} : {})}} : {}) } : null;
    const requirement=rowAssertion&&countRequirement(item,item.proof,this.workspace);
    if(requirement) {
      item.partialCheck={...item.proof,count:requirement};item.proof=null;item.status='needs_work';item.reason='distinct_count_unverified';
      return {id,passed:false,local_check_passed:true,stableTargets,revision:item.revision,definition:item.definition};
    }
    return { id, passed, stableTargets, revision: item.revision, definition: item.definition };
  }
  bindVerification(binding,evidence,currentDependencies) {
    const id = binding?.subgoal_id, item = this.state.items[id];
    if (!item || binding.revision !== item.revision) throw new Error('verification binding needs a known subgoal_id and its current revision');
    if (['blocked','deferred'].includes(item.status)) throw new Error('explicitly return a blocked/deferred goal to pending before binding verification');
    if (!item.definition.verification) throw new Error('register an explicit verification definition before binding evidence');
    const row = evidence?.[binding.evidence_id];
    if (!row || row.id !== binding.evidence_id || row.tool !== 'bash' || row.executed !== true || row.complete !== true || !Number.isInteger(row.exitCode) || (row.jobStage && row.jobStage !== 'final')) throw new Error('verification binding needs complete actual bash execution evidence');
    if (!verificationMatches(item.definition.verification.arguments,row)) throw new Error('evidence command does not match the current verification; explicitly update the definition before binding');
    if ((item.lastAssessment===item.revision+':'+item.lastEvidence&&Number(item.lastEvidence?.slice(1))>Number(row.id.slice(1))) ||
        Object.values(evidence).some(later => Number(later.id?.slice(1)) > Number(row.id.slice(1)) && verificationMatches(item.definition.verification.arguments,later) && later.executed === true && later.complete === true)) throw new Error('a later execution of this verification exists; bind its current result instead');
    // A caller passes trusted harness evidence and fresh target fingerprints, not
    // a model-supplied pass flag. The exact executed command remains auditable.
    this.sync(currentDependencies ?? {});
    if (item.proof?.evidence === row.id && item.proof.revision === item.revision && item.status === 'check_passed') return { id, passed: true, stableTargets: true, revision: item.revision, duplicate: true, definition: item.definition };
    const result = this.recordCheck(id,row,currentDependencies); this.invalidateDependents(); this.advanceFocus(); return result;
  }
  frontier() {
    const items = this.state.items, ready = Object.keys(items).filter(id => !items[id].dependencyProblem&&!['check_passed','blocked','deferred'].includes(items[id].status) && !this.unmet(id).length);
    const descendants = id => { const reached = new Set([id]); for (const _ of Object.keys(items)) for (const [k,r] of Object.entries(items)) if (r.definition.depends_on.some(d => reached.has(d))) reached.add(k); return reached.size; };
    const priority = id => ({needs_recheck:2,needs_work:1}[items[id].status]??0);
    ready.sort((a,b)=>priority(b)-priority(a)||descendants(b)-descendants(a)||Number(a.slice(1))-Number(b.slice(1)));
    const preferred = ready.includes(this.state.active) && priority(this.state.active) === priority(ready[0]);
    return { ready, suggested:preferred?this.state.active:ready[0]??null };
  }
  advanceFocus() {
    const previous=this.state.active,{suggested,ready}=this.frontier();this.state.active=suggested;
    return {previous,active:suggested,ready,changed:previous!==suggested};
  }
  view() {
    const items=this.state.items,{suggested,ready}=this.frontier();
    const scopes=this.proofScopes();
    const counts=this.countObligations();
    return { active: this.state.active, suggested, root_goal:this.state.rootGoal??null,
      diagnostic_focus:!suggested?Object.keys(items).find(id=>items[id].dependencyProblem)??null:null,
      diagnostic_instruction:'Resolve dependency cycles or missing prerequisite definitions; a diagnostic focus is not execution permission or a passed prerequisite.',
      goals: Object.entries(items).map(([id,x]) => ({ id, title: x.definition.title, status: x.status==='check_passed'?'local_check_passed':x.status, dependency_unresolved:x.dependencyProblem??null, revision:x.revision, verification_status:x.definition.verification?'defined':'awaiting_definition', depends_on: x.definition.depends_on, evidence: x.lastEvidence })),
      ...(scopes ? {local_checks:scopes} : {}),
      ...(counts.length ? {count_obligations:counts} : {}),
      ready, focus: suggested ? items[suggested].definition : null, notices: this.state.notices, taskSuccess: null };
  }
}
