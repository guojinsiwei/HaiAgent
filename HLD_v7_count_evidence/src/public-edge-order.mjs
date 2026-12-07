import {boundedDistinctRecordValues} from './csv-measurement.mjs';
import {reviewInstructionLines} from './public-contract.mjs';

const symbol='([a-z])';
const label='([a-z][a-z0-9_-]{0,31})';
const roots=[
  new RegExp(`^(?:node )?${label} (?:has no (?:parents|incoming edges)|is (?:the |a )?root(?: node)?)$`,'iu'),
  new RegExp(`^the root(?: node)? is ${label}$`,'iu')
];
const narrativeRule=new RegExp(`^there may be edges not involving ${symbol} for which directionality is not clear, in this case you may assume that the node la(?:beled|belled) with the letter that comes first in the alphabet is the child of the node that comes second$`,'iu');
const briefRule=/^(?:if|when) (?:the |an? )?(?:edge )?(?:direction(?:ality)?|orientation) is (?:ambiguous|unclear|not clear), (?:the (?:alphabetically earlier|lexicographically smaller) (?:node|label|letter) (?:is|should be|must be) the child|(?:use|choose|treat) the alphabetically earlier (?:node|label|letter) as the child)$/iu;

function publicStatements(task) {
  return reviewInstructionLines(task,{listedPaths:new Set()}).join('\n').split(/\n[ \t]*\n/u)
    .filter(p=>!/(?:^|\n)\s*(?:#+\s*)?(?:examples?|counterexamples?|optional|hypothetical)\b[^\n]*:/iu.test(p))
    .flatMap(p=>p.split(/(?<=[.!?])\s+|\n[ \t]*(?=(?:[-*]|\d+[.)])\s)|(?<=:)\n/u))
    .map(s=>s.trim().replace(/^(?:[-*]|\d+[.)])\s+/u,''))
    .filter(Boolean);
}

// Only an unconditional, uniquely named root can supply a public counterexample.
// The alphabetic tie-break used for ambiguous edges is irrelevant to this check.
export function publicRoot(task) {
  if(typeof task!=='string'||task.length>120000||!/(?:parents?|incoming edges?|root)/iu.test(task)||
    /^\s*(?:examples?|counterexamples?|hypothetical|optional)\s*:/imu.test(task))return null;
  let declaration=null;
  for(const quote of publicStatements(task)) {
    const line=quote.replace(/\s+/gu,' ').replace(/[.!]$/u,'');
    const name=roots.map(pattern=>pattern.exec(line)).find(Boolean)?.[1];
    if(name&&!declaration)declaration={name,quote};
    else if(name||/\b(?:root|(?:has|have) (?:no |an? |one )?(?:parents?|incoming edges?))\b/iu.test(line))return null;
  }
  return declaration;
}

export function publicEdgeOrder(task,columns,values) {
  if(typeof task!=='string'||task.length>120000||!Array.isArray(columns)||columns.length!==2||
      !Array.isArray(values)||!values.length)return null;
  if(/^\s*(?:examples?|counterexamples?|hypothetical|optional)\s*:/imu.test(task))return null;
  const records=boundedDistinctRecordValues(values,values.length,values.length,columns);
  if(!records)return null;
  const names=columns.map(name=>name.toLowerCase());
  const pair=[['from','to'],['source','target']].find(parts=>parts.every(name=>names.includes(name)));
  if(!pair)return null;
  const [source,destination]=pair.map(name=>names.indexOf(name));
  const declarations=[],rules=[];
  for(const quote of publicStatements(task)) {
    const line=quote.replace(/\s+/gu,' ').replace(/[.!]$/u,'');
    const root=roots.map(pattern=>pattern.exec(line)).find(Boolean)?.[1];
    if(root){declarations.push({root,quote});continue;}
    const narrative=narrativeRule.exec(line);
    if(narrative||briefRule.test(line))rules.push({root:narrative?.[1],quote});
    // A second, unfamiliar direction rule or root qualification is ambiguous.
    else if((/\b(?:alphabet\w*|lexicograph\w*)\b/iu.test(line)&&/\b(?:child|parent)\b/iu.test(line))||
      /\b(?:root|has (?:(?:no|one|a) )?parents?|has (?:(?:no|one|an?) )?incoming edges?)\b/iu.test(line))return null;
  }
  if(declarations.length!==1||rules.length!==1)return null;
  const {root,quote:rootQuote}=declarations[0],rule=rules[0];
  if(rule.root!==undefined&&rule.root!==root)return null;
  // Ordering within one letter case is unambiguous and locale-independent.
  const letter=/^[A-Z]$/u.test(root)?/^[A-Z]$/u:/^[a-z]$/u;
  if(!letter.test(root))return null;
  const pairs=[],seen=new Set();let rootHasIncoming=false;
  for(const record of records) {
    const parent=record[source],child=record[destination];
    if(!letter.test(parent)||!letter.test(child)||parent===child)return null;
    const [earlier,later]=[parent,child].sort(),key=earlier+later;
    if(seen.has(key))return null;
    seen.add(key);
    if(child===root)rootHasIncoming=true;
    if(parent!==root&&child!==root)pairs.push({parent,child,earlier,child_is_earlier:child===earlier});
  }
  return {public_rule:rule.quote,public_root_statement:rootQuote,source_column:columns[source],destination_column:columns[destination],
    root,root_has_incoming:rootHasIncoming,non_root_pairs:pairs,all_non_root_children_earlier:pairs.length?pairs.every(p=>p.child_is_earlier):null,
    qualification:'The ordering applies when direction is ambiguous. For a reversed pair, determine whether independent evidence resolves its direction. Letter order alone does not identify statistical causality.'};
}
