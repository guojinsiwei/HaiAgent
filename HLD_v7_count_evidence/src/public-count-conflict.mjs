import {publicDeclaredEntityCount} from './subgoals.mjs';
import {artifactTarget} from './artifacts.mjs';

// Terminal admission may use only a count attributable to the user's deliverable.
// Recognize a small set of affirmative English instructions. Other wording leaves
// the measurement available to the Solver without making it a completion gate.
const cardinal=String.raw`(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)`;
const amount=`(?:(?:exactly|precisely) )?${cardinal} (?:total )?(?:(?:distinct|unique) )?[a-z]+`;
const csv=String.raw`[\w./-]+\.csv`;
const object=String.raw`[a-z][\w-]*(?: [a-z][\w-]*){0,2}`;
const exportVerb='(?:save|write|export|store)';
const direct=[
  new RegExp(`^(?<path>${csv}) (?:must|shall) (?:have|contain|consist of) (?<count>${amount})$`,'iu'),
  new RegExp(`^${exportVerb} (?<count>${amount}) (?:to|in|as) (?<path>${csv})$`,'iu')
];
const namedCount=new RegExp(`^there (?:are|is) (?<count>${amount}) in the (?<object>${object}?)(?: that the (?:data|dataset|samples?) (?:was|were) (?:sampled|drawn|derived) from)?$`,'iu');
const objectCount=new RegExp(`^the (?<object>${object}) (?:has|contains) (?<count>${amount})$`,'iu');
const namedExport=new RegExp(`^${exportVerb} the (?<entity>[a-z]+) of the (?<object>${object}) (?:to|as|in) (?<dest>.+)$`,'iu');
const destination=new RegExp(`^(?<path>${csv})(?: in the (?:same )?format(?: as above)?| in the following format)?$`,'iu');

function statements(task) {
  return task.replace(/`{3}[\s\S]*?(?:`{3}|$)/gu,' ').replaceAll('`','').replaceAll('\r','')
    .replace(/\bformat:[ \t]*\n(?:[ \t]*(?:[a-z]+,[a-z]+|\.\.\.)[ \t]*(?:\n|$))+/giu,'format\n\n')
    .replace(/(:[ \t]*\n)(?:[ \t]*\n)+(?=[ \t]*(?:[-*]|\d+[.)])\s)/gu,'$1')
    .split(/(?:\n[ \t]*){2,}/u)
    .filter(p=>!/^.*\b(?:examples?|optionally|optional|if|unless|never|not|ignore|avoid|excluded?)\b[^:\n]*:[ \t]*(?:\n|$)/imu.test(p))
    .flatMap(p=>p.split(/\n[ \t]*(?=(?:[-*]|\d+[.)])\s)|\.(?=\s|$)/u))
    .map(s=>s.trim().replace(/^(?:[-*]|\d+[.)])\s+/u,'')
      .replace(/\s+/gu,' ').trim()).filter(Boolean);
}

function localName(root,raw) {
  if(typeof raw!=='string'||!raw.endsWith('.csv'))return null;
  try{return artifactTarget(root,raw);}catch{return null;}
}

export function publicCountConflicts(task,requestedPaths,obligations,dependencies,root='/app') {
  if(typeof task!=='string'||!Array.isArray(requestedPaths)||!requestedPaths.length||
    !Array.isArray(obligations)||!obligations.some(o=>o?.status==='contradicted'))return [];
  // Count semantics can change explicitly even across sentences.
  if(/\b(?:multigraph|parallel edges|(?:duplicates?|(?:duplicate|repeated) (?:records?|rows?|edges?)) (?:are |may be )?(?:allowed|permitted|counted)|count(?:ing)? duplicates)\b/iu.test(task))return [];
  const claims=[],named=[],exports=[];
  const lines=statements(task);
  for(const [index,line] of lines.entries()) {
    const written=direct.map(re=>re.exec(line)?.groups).find(Boolean);
    if(written)claims.push({path:localName(root,written.path),count:written.count,index});
    const declaration=(namedCount.exec(line)??objectCount.exec(line))?.groups;
    if(declaration)named.push({object:declaration.object.toLowerCase(),count:declaration.count});
    const output=namedExport.exec(line)?.groups;
    if(output)exports.push({object:output.object.toLowerCase(),entity:output.entity.toLowerCase(),path:localName(root,destination.exec(output.dest)?.groups.path),index});
  }
  for(const declaration of named) {
    const entity=declaration.count.split(' ').at(-1).toLowerCase();
    // An input's cardinality need not hold after an in-place transformation.
    // Object names come from the restricted word grammar above.
    const changed=new RegExp(`\\b(?:(?:modify|alter|transform|change|edit|mutate|update|replace|intervene on) the ${declaration.object}|(?:add|remove|insert|delete)\\b.*\\b(?:from|in|to) the ${declaration.object})\\b`,'iu');
    if(lines.some(s=>changed.test(s)))continue;
    const writes=exports.filter(e=>e.entity===entity&&e.object===declaration.object);
    const destinations=new Set(writes.map(e=>e.path));
    if(destinations.size===1&&!destinations.has(null))claims.push({path:writes[0].path,count:declaration.count,index:writes[0].index});
  }
  const requested=new Set(requestedPaths.map(p=>localName(root,p)).filter(Boolean));
  const edits=/\b(?:overwrite|replace|update|remove|drop|deduplicate|transform|insert|append|truncate|delete|add|filter|modify|edit)\b/iu;
  const mutations=lines.flatMap((line,index)=>{
    if(!edits.test(line))return [];
    const paths=Array.from(line.matchAll(new RegExp(csv,'giu')),m=>localName(root,m[0]));
    return [{index,paths}];
  });
  return obligations.filter(o=>{
    if(o?.status!=='contradicted'||!requested.has(o.source)||!/^file:[a-f0-9]{64}$/u.test(o.fingerprint)||
       dependencies?.[o.source]!==o.fingerprint||!Number.isSafeInteger(o.expected)||typeof o.entity!=='string')return false;
    const matching=claims.filter(c=>c.path===o.source&&c.count.split(' ').at(-1).toLowerCase()===o.entity);
    return matching.length>0&&matching.every(c=>publicDeclaredEntityCount(c.count,o.expected,o.entity)&&
      !mutations.some(m=>m.index>c.index&&(m.paths.includes(c.path)||m.index===c.index+1&&!m.paths.length)));
  });
}
