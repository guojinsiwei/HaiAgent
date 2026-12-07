import {createHash} from 'node:crypto';
import path from 'node:path';
import {artifactTarget} from './artifacts.mjs';

const endpoint=/^[A-Za-z0-9_][\w.-]{0,39}$/u;
const endpoints=new Set(['from,to','source,target','dst,src']);
const identifier='[A-Za-z_][A-Za-z_0-9]*';
const markerLine=/^([A-Za-z][A-Za-z0-9_ -]{0,31}?)(?:\s*:\s*|\s+)(\[.*)$/u;
const scalar=String.raw`(?:True|False|None|-?\d+(?:\.\d+)?(?:e[-+]?\d+)?|'[\w .-]{0,40}'|"[\w .-]{0,40}")`;
const keyword=`${identifier}\\s*=\\s*${scalar}`;
const estimation=new RegExp(`^${identifier}\\((${identifier})\\)\\.${identifier}\\(\\s*(?:${keyword}(?:\\s*,\\s*${keyword})*)?\\s*\\)$`,'u');
const projection=new RegExp(`^(${identifier})\\[\\[\\s*(['"])(\\w+)\\2\\s*,\\s*(['"])(\\w+)\\4\\s*\\]\\]\\.values\\.tolist\\(\\)$`,'u');

function pairSet(rows) {
  if(!Array.isArray(rows)||!rows.length||rows.length>8)return null;
  const pairs=new Set(),vertices=new Set();
  for(const row of rows) {
    if(!Array.isArray(row)||row.length!==2||!row.every(v=>typeof v==='string'&&endpoint.test(v))||row[0]===row[1])return null;
    const key=JSON.stringify([...row].sort());
    if(pairs.has(key))return null;
    pairs.add(key);vertices.add(row[0]);vertices.add(row[1]);
  }
  return {pairs,vertices};
}

function decodePairs(text) {
  if(text.length>1500)return null;
  if(/^\[\s*\[/u.test(text)) {
    try{return pairSet(JSON.parse(text));}catch{return null;}
  }
  // Exact Python repr of a short list of string pairs. No eval, escapes,
  // arbitrary expressions, trailing commentary, or partial match.
  const tuple=/\(\s*(['"])([\w.-]{1,40})\1\s*,\s*(['"])([\w.-]{1,40})\3\s*\)/guy;
  if(text[0]!=='['||!text.endsWith(']'))return null;
  const body=text.slice(1,-1).trim(),rows=[];
  let index=0;
  while(index<body.length&&rows.length<8) {
    tuple.lastIndex=index;
    const match=tuple.exec(body);
    if(!match)return null;
    rows.push([match[2],match[4]]);
    index=tuple.lastIndex;
    if(index===body.length)break;
    const sep=/^\s*,\s*/u.exec(body.slice(index));
    if(!sep||index+sep[0].length===body.length)return null;
    index+=sep[0].length;
  }
  return index===body.length?pairSet(rows):null;
}

// Accept a single public CSV read and a marker printed with a value derived
// from its bound variable. A redirected Python command must display the very
// same log and its recorded inner exit code. An unrelated echo is insufficient.
function printedFromInput(row,marker,source,workspace) {
  const match=/^(?:cd (?<cd>[\w./-]+) && )?(?:timeout [1-9]\d* )?python(?:3(?:\.\d+)?)?\s+(?:-u\s+)?-c\s+(?<q>["'])(?<code>[\s\S]*?)\k<q>(?:\s*>\s*(?<log>\/tmp\/[\w.-]+)\s+2>&1;\s*echo "EXIT=\$\?";\s*(?:tail -[1-9]\d*|cat) \k<log>)?\s*$/u.exec(row.command);
  if(!match||match.groups.log&&!/^EXIT=0\r?\n/u.test(row.stdout))return false;
  const code=match.groups.code;
  if((code.match(/\bread_csv\s*\(/gu)??[]).length!==1||/\b(?:open|load|loadtxt|read_(?!csv\b)\w+|exec|eval|system|popen)\s*\(|\b(?:subprocess|requests)\./u.test(code))return false;
  const input=new RegExp(`^(${identifier})\\s*=\\s*${identifier}\\.read_csv\\(\\s*(['"])([\\w./-]+\\.csv)\\2\\s*\\)$`,'u');
  const command=code.split(/[\n;]/u).map(s=>s.trim()).filter(Boolean),derived=new Set();
  let printed=0;
  for(const statement of command) {
    const src=input.exec(statement);
    if(src){
      if(source!==undefined||workspace!==undefined) {
        if(typeof workspace!=='string'||!path.isAbsolute(workspace)||typeof source!=='string')return false;
        const {cd}=match.groups,workdir=row.arguments?.workdir??row.workdir??'.';
        if(typeof workdir!=='string'||row.arguments?.env||cd&&!path.isAbsolute(cd)&&cd!=='.'&&!cd.startsWith('./'))return false;
        try{
          const resolved=path.resolve(workspace,workdir,cd??'.',src[3]);
          if(artifactTarget(workspace,resolved)!==source)return false;
        }catch{return false;}
      }
      derived.add(src[1]);continue;
    }
    const assignment=new RegExp(`^(${identifier})\\s*=\\s*(.+)$`,'u').exec(statement);
    if(assignment) {
      const [,name,expression]=assignment;
      // Single-frame estimate with literal settings, or exactly two endpoint
      // columns. A join, foreign operand or later rebinding breaks lineage.
      const fit=estimation.exec(expression),project=projection.exec(expression);
      const based=fit&&derived.has(fit[1])||project&&derived.has(project[1])&&
        endpoints.has([project[3],project[5]].map(c=>c.toLowerCase()).sort().join(','));
      derived.delete(name);if(based)derived.add(name);
      continue;
    }
    const output=/^print\(\s*(['"])([A-Za-z][A-Za-z0-9_ -]{0,31}:?)\1\s*,\s*(.*?)\s*(?:,\s*flush\s*=\s*True)?\)$/u.exec(statement);
    if(!output||output[2].replace(/:$/u,'')!==marker) {
      if(/^(?:import |from |warnings\.filterwarnings\(|print\()/u.test(statement))continue;
      return false;
    }
    let expr=output[3];
    for(let i=0;i<3;i++) {
      const wrapped=/^(?:sorted|list|json\.dumps)\((.+)\)$/u.exec(expr);
      if(!wrapped)break;
      expr=wrapped[1];
    }
    const operand=new RegExp(`^(${identifier})(?:\\.(?:edges|pairs|links)\\(\\))?$`,'u').exec(expr);
    if(!operand||!derived.has(operand[1]))return false;
    printed++;
  }
  return printed===1;
}

// Caller supplies only observations pinned to the same public input version.
// Compare undirected endpoint sets; neither this algorithm nor the earlier
// observation determines direction, causality, or task correctness.
export function compareObservedPairs(columns,artifactValues,rows,source,workspace) {
  if(!Array.isArray(columns)||columns.length!==2||!columns.every(c=>typeof c==='string')||
     !endpoints.has(columns.map(c=>c.toLowerCase()).sort().join(','))||!Array.isArray(rows))return null;
  const artifact=pairSet(artifactValues);if(!artifact)return null;
  let prior=null;
  for(const row of rows) {
    if(!/^E[1-9]\d*$/u.test(row?.id)||typeof row.command!=='string'||row.command.length>8192||
       typeof row.stdout!=='string'||row.stdout.length>8192||row.stdout_excerpt||row.displayPartial||
       row.complete===false||row.executed===false||row.nativeToolError||row.exitCode!==undefined&&row.exitCode!==0||
       /\.\.\.|…|\[(?:truncated|omitted)\b|\bTraceback\b/iu.test(row.stdout))continue;
    if(row.rawHashes?.stdout&&createHash('sha256').update(row.stdout).digest('hex')!==row.rawHashes.stdout)continue;
    const matches=row.stdout.split(/\r?\n/u).map(line=>markerLine.exec(line.trim())).filter(Boolean);
    if(matches.length!==1)continue;
    const [,marker,text]=matches[0],candidate=decodePairs(text);
    if(!candidate||candidate.vertices.size!==artifact.vertices.size||[...candidate.vertices].some(v=>!artifact.vertices.has(v))||
       !printedFromInput(row,marker,source,workspace))continue;
    const overlap=[...candidate.pairs].filter(p=>artifact.pairs.has(p));
    if(!overlap.length)continue;
    const signature=JSON.stringify([marker,[...candidate.pairs].sort()]);
    if(prior&&prior.signature!==signature)return null;
    const difference=(a,b)=>[...a].filter(p=>!b.has(p)).sort().map(p=>JSON.parse(p));
    prior={signature,result:{evidence_id:row.id,marker,artifact_only_pairs:difference(artifact.pairs,candidate.pairs),
      prior_only_pairs:difference(candidate.pairs,artifact.pairs),shared_pair_count:overlap.length}};
  }
  return prior?.result??null;
}
