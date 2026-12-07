import {reviewInstructionLines} from './public-contract.mjs';
import {clip} from './terminal.mjs';
import {compareObservedPairs} from './pair-comparison.mjs';
import {publicEdgeOrder,publicRoot} from './public-edge-order.mjs';
import {measureCsvRecords} from './csv-measurement.mjs';

// An advisory link between two explicitly named public artifacts. Repeated
// nouns alone cannot establish which data produced a particular deliverable.
const file=String.raw`[\w./-]+\.[a-z][a-z0-9]{0,9}`;
const noun=String.raw`[a-z][\w-]*(?: [a-z][\w-]*){0,4}`;
const declared=new RegExp(`^you are (?:provided with|given) (?:the |an? )?(?:(?:input|source) )?(?:data(?:set)?|file)\\b[^;:.!?]{0,180} (?:in|at) (${file})$`,'iu');
const directDeclaration=new RegExp(`^(?:the )?(?:input|source) (?:data(?:set)?|file) (?:is |is (?:provided |located )?(?:in|at) )(${file})$`,'iu');
const derivation=new RegExp(`^(?:(?:your (?:first |next )?task is to|you must|please) )?(?:recover|reconstruct|derive|compute|calculate|infer|estimate|learn) (?:the |an? )?(${noun}) (?:using|from|based on) (.+)$`,'iu');
const inputPath=new RegExp(`^(?:(?:the )?(?:(?:provided|input|source) )?(?:data(?:set)?|file)(?: (?:in|at|from))? )?(${file})$`,'iu');
const given=/^(?:the )?(?:provided|given|supplied|input|source) (?:data(?:set)?|file)$/iu;
const destination=new RegExp(`^(?:save|write|export|store) (?:the )?(?:[a-z][\\w-]*(?: [a-z][\\w-]*){0,2} of the )?(${noun}) (?:to|in|as) (${file})(?: (?:in the (?:same )?format(?: as above)?|in the following format))?:?$`,'iu');

function localPath(path) {
  if(typeof path!=='string')return null;
  const name=path.replace(/^(?:\/app\/|\.\/)/u,'');
  return new RegExp('^'+file+'$','iu').test(name)&&name.split('/').every(part=>part&&part!=='.'&&part!=='..')?name:null;
}

function statements(task) {
  const lines=reviewInstructionLines(task,{listedPaths:new Set()});
  return lines.join('\n').split(/\n[ \t]*\n/u)
    .filter(p=>!/(?:^|\n)\s*(?:#+\s*)?(?:examples?|optional|hypothetical)\b[^\n]*:/iu.test(p))
    .flatMap(p=>p.split(/(?<=[.!?])\s+|\n[ \t]*(?=(?:[-*]|\d+[.)])\s)|(?<=:)\n/u))
    .map(s=>s.trim().replace(/^(?:[-*]|\d+[.)])\s+/u,''))
    .filter(Boolean);
}

const objectName=name=>name.toLowerCase().replace(/^underlying /u,'');
const test='Compare a concrete property of this output with an independent result derived from the named input. A schema, descriptive summary, or matching count alone cannot test agreement.';

export function publicInputBasis(task,target) {
  const output=localPath(target);
  if(!output||typeof task!=='string'||task.length>120000)return null;
  const inputs=new Set(),objects=new Map(),matches=[];
  let previous=null;
  for(const quote of statements(task)) {
    const line=quote.replaceAll('`','').replace(/\s+/gu,' ').replace(/[.!?]$/u,'').trim();
    const inputDeclaration=(directDeclaration.exec(line)??declared.exec(line))?.[1];
    if(inputDeclaration && [...line.matchAll(new RegExp(file,'giu'))].length===1)inputs.add(localPath(inputDeclaration));

    // Keep output verbs and their explicit source statement together when
    // both appear in a single imperative. Unbound pronouns expire after it.
    const [operation,save]=line.split(/,? and (?=(?:save|write|export|store) )/iu);
    const derived=derivation.exec(operation);
    let current=null;
    if(derived) {
      const object=objectName(derived[1]),source=derived[2];
      const input=given.test(source)&&inputs.size===1?[...inputs][0]:localPath(inputPath.exec(source)?.[1]);
      current=input?{object,input,quote}:null;
      // A second derivation can refer to a different version of this object.
      if(objects.has(object))objects.set(object,null);
      else objects.set(object,current);
    }
    const exported=destination.exec(save??line);
    if(exported&&localPath(exported[2])===output) {
      const object=objectName(exported[1]);
      const basis=/^(?:it|result|output)$/u.test(object)?(save?current:previous):objects.get(object);
      matches.push(basis&&basis.input!==output?{input:basis.input,output,public_requirement:basis.quote,test}:null);
    }
    if(/\b(?:modify|alter|change|intervene on|transform|update|edit|replace) (?:the |this |that )/iu.test(line))objects.clear();
    previous=current;
  }
  return matches.length===1?matches[0]:null;
}

// Read the declared output even when the Solver never registers a subgoal or
// submits for review. Restrict this advisory to one explicitly derived graph.
export function deliveryRootCheck(workspace) {
  let context, target, declaration, lastFingerprint, lastResult;
  return async function inspect(task,requested,dependencies) {
    const key=JSON.stringify([task,requested]);
    if(key!==context) {
      context=key;
      declaration=publicRoot(task);
      const graphs=declaration?requested.filter(name=>/\.csv$/iu.test(name)&&
        /\b(?:graph|dag|tree|network|edges?)\b/iu.test(publicInputBasis(task,name)?.public_requirement??'')):[];
      target=graphs.length===1?graphs[0]:null;
      lastFingerprint=null;
    }
    const fingerprint=dependencies[target];
    if(!target||!/^file:[a-f0-9]{64}$/u.test(fingerprint??''))return null;
    if(fingerprint===lastFingerprint)return lastResult;
    const file=target, root=declaration;
    const table=await measureCsvRecords(workspace,file,fingerprint);
    if(!table||context!==key)return null;
    const columns=table.columns.map(c=>c.toLowerCase());
    const schema=[['from','to'],['source','target'],['parent','child']].find(pair=>
      columns.length===2&&pair.every(c=>columns.includes(c)));
    const [source,destination]=schema?.map(c=>columns.indexOf(c))??[];
    const incoming=schema?table.distinct_record_values?.find(row=>row[destination]===root.name):null;
    lastFingerprint=fingerprint;
    lastResult=incoming?{path:file,fingerprint,requirement:root.quote,
      observed:{[table.columns[source]]:incoming[source],[table.columns[destination]]:incoming[destination]},
      next_step:'This row points into the declared root. Check how the named columns are written, repair the export if reversed, and revalidate outputs derived from it.'}:null;
    return lastResult;
  };
}

// Reuse public observations only for the exact input version. Commands and
// stdout stay together so a diagnostic cannot masquerade as a derived result.
function currentInputReceipts(basis,state) {
  const input=basis.input, fp=state.dependencies?.[input];
  if(!/^file:[0-9a-f]{64}$/u.test(fp??''))return [];
  const escape=name=>name.replace(/[.*+?^${}()|[\]\\]/gu,'\\$&');
  const mention=name=>new RegExp('(?<![\\w.\\/-])(?:/app/|\\./)?'+escape(name)+'(?![\\w.\\/-])','u');
  const src=mention(input), dest=mention(basis.output);
  return Object.values(state.evidence??{}).filter(row=>/^E[1-9]\d*$/u.test(row.id)&&row.complete&&row.executed&&row.exitCode===0&&
    !row.nativeToolError&&typeof row.command==='string'&&src.test(row.command)&&!dest.test(row.command)&&
    row.dependenciesBefore?.[input]===fp&&row.dependenciesAfter?.[input]===fp&&typeof row.stdout==='string'&&row.stdout.trim())
    .sort((a,b)=>Number(a.id.slice(1))-Number(b.id.slice(1)));
}

export function inputObservationContext(basis,state,columns,values,workspace) {
  const recent=currentInputReceipts(basis,state);
  if(!recent.length)return {};
  const comparison=compareObservedPairs(columns,values,recent,basis.input,workspace);
  if(comparison) {
    const receipt=recent.find(row=>row.id===comparison.evidence_id);
    const differs=comparison.artifact_only_pairs.length||comparison.prior_only_pairs.length;
    const source=columns.find(c=>['from','source','src'].includes(c.toLowerCase()));
    const order=differs?null:publicEdgeOrder(state.taskGoal,columns,values);
    return {comparison:{...comparison,prior_command:clip(receipt.command,600),
      ...(!differs?{source_column:source,destination_column:columns.find(c=>c!==source),...(order?{observed_public_direction_check:order}:{})}:{}),
      scope:'Compares unordered pairs with one independent computation on the identified input. This comparison does not establish the direction or the correctness of that computation.'},
      test:differs?'Resolve the listed disagreements before using this artifact downstream. Compare the specific disputed pairs against the same input and report or repair the discrepancy.'
        :order?.root_has_incoming?'A measured edge enters the declared parentless root. Check the named source and destination columns, repair the affected direction and revalidate.'
        :order?.all_non_root_children_earlier===false?'Check whether the input resolves the direction of each listed exception. The public alphabetical convention applies only to ambiguous directions.'
        :order?'The observed direction check and independent pair comparison are already available. Use these results. For a stronger check of reconstruction, compare the candidate with an alternative on the original input using a distinct statistic, conditional relationship, or predictive score. Select a tool action that performs the comparison before committing to downstream outputs.'
        :'Pair membership has independent evidence. For the remaining directional rule, evaluate the public predicate over named source and destination columns before using the artifact downstream.'};
  }
  const selected=recent.length===1?[recent[0]]:[recent[0],recent.at(-1)];
  return {prior_input_observations:selected.map(row=>({evidence_id:row.id,command:clip(row.command,360),observed_output:clip(row.stdout,850)}))};
}
