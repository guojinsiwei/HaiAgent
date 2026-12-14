import {readFile, writeFile, mkdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {getEncoding} from 'js-tiktoken';
import {createFilter, families, makePolicy} from '../src/filter.mjs';
import {profileRun, fitProfiles} from '../src/learning.mjs';
import {anchors, labeledSteps} from '../src/demand.mjs';
import {loadTraces} from './traces.mjs';

const encoder = getEncoding('cl100k_base');
const hosts = ['HLD','Recuris'];
const out = fileURLToPath(new URL('../results/',import.meta.url));
const reference = makePolicy('fixed-focus',Object.fromEntries(families.map(k=>[k,'focus'])),[]);
const numeric = ['tasks','steps','matchedSteps','receipts','strict','strictHits','broad','broadHits',
  'strictLostFromDelta','broadLostFromDelta','broadMissReceipts','tokens','bytes','changedReceipts'];
const empty = () => Object.fromEntries(numeric.map(k => [k,0]));
const hash = x => createHash('sha256').update(x).digest('hex');

function evaluate(run,policy) {
  const stats = {...empty(),tasks:1,steps:run.steps.length};
  const strict = labeledSteps(run.steps), broad = labeledSteps(run.steps,{includeSeen:true});
  const modeCounts = {};
  const bodyHash = createHash('sha256');
  let i=0;
  const adapter = createFilter({host:run.host,policy,taskId:run.taskId,allowTransfer:true,trial:true,
    onView({context,mode,rendered}) {
      const id = context.view.id;
      const words = anchors(rendered.stdout + '\n' + rendered.stderr);
      const fixed = anchors(context.view.stdout + '\n' + context.view.stderr);
      const missed = [...broad[i].get(id)].some(w => !words.has(w));
      stats.receipts++;
      stats.changedReceipts += Number(rendered.stdout !== context.view.stdout || rendered.stderr !== context.view.stderr);
      modeCounts[mode] = (modeCounts[mode] ?? 0)+1;
      stats.broadMissReceipts += Number(missed);
      for (const [key,labels] of [['strict',strict[i]],['broad',broad[i]]]) {
        for (const word of labels.get(id)) {
          stats[key]++;
          if (words.has(word)) stats[key+'Hits']++;
          else if (fixed.has(word)) stats[key+'LostFromDelta']++;
        }
      }
    }});
  for (const step of run.steps) {
    const text = adapter.observe(step.receipts);
    bodyHash.update(String(Buffer.byteLength(text))+'\n'+text);
    stats.bytes += Buffer.byteLength(text);
    stats.tokens += encoder.encode(text,[],[]).length;
    if (step.nextText) stats.matchedSteps++;
    i++;
  }
  return {...stats,modeCounts,outputSha256:bodyHash.digest('hex')};
}

function compare(x,y) {
  const delta = [y.tokens-x.tokens,x.strictHits-y.strictHits,x.broadHits-y.broadHits];
  if (delta.every(d => d===0)) return 'tie';
  if (delta.every(d => d>=0)) return 'own';
  if (delta.every(d => d<=0)) return 'swapped';
  return 'tradeoff';
}
async function runExperiment() {
  const {runs,provenance} = await loadTraces();
  const rows = [], policies = {}, totals = {};
  for (const dataset of new Set(runs.map(x => x.benchmark))) {
    const local = runs.filter(r => r.benchmark===dataset);
    const ids = [...new Set(local.map(r => r.taskId))].sort();
    for (const taskId of ids) for (const host of hosts) {
      if (local.filter(r => r.host===host && r.taskId===taskId).length!==1) throw new Error('Unpaired manifest: '+taskId);
    }
    const profiles = local.map(profileRun);
    policies[dataset] = Object.fromEntries(hosts.map(host => [host,fitProfiles(host,profiles.filter(p=>p.host===host))]));
    for (const taskId of ids) {
      const candidates = Object.fromEntries(hosts.map(host => [host,fitProfiles(host,
        profiles.filter(p=>p.host===host && p.taskId!==taskId))]));
      for (const host of hosts) {
        const run = local.find(r => r.taskId===taskId && r.host===host);
        const other = hosts.find(h=>h!==host);
        const arms = {delta:null,own:candidates[host],swapped:candidates[other],fixedFocus:reference};
        const cache = new Map(), scores = {};
        for (const [arm,policy] of Object.entries(arms)) {
          const key = families.map(k=>policy?.rules[k]??'full').join('/');
          if (!cache.has(key)) cache.set(key,evaluate(run,policy));
          scores[arm] = cache.get(key);
        }
        const bucket = totals[dataset] ??= {};
        const hostTotal = bucket[host] ??= {arms:{},comparison:{own:0,swapped:0,tie:0,tradeoff:0},
          identicalOwnSwappedOutputs:0,noStrictEvidence:0};
        for (const [arm,score] of Object.entries(scores)) {
          const dest = hostTotal.arms[arm] ??= empty();
          for (const k of numeric) dest[k]+=score[k];
        }
        const comparison = compare(scores.own,scores.swapped);
        hostTotal.comparison[comparison]++;
        hostTotal.identicalOwnSwappedOutputs += Number(scores.own.outputSha256===scores.swapped.outputSha256);
        hostTotal.noStrictEvidence += Number(scores.own.strict===0);
        rows.push({dataset,taskId,host,archiveSha256:run.archiveSha256,policies:candidates,comparison,scores});
      }
    }
  }
  const protocol = await readFile(new URL('./PROTOCOL.md',import.meta.url));
  return {schema:1,split:'leave-one-paired-task-out-within-benchmark',tokenizer:'cl100k_base via js-tiktoken 1.0.21',
    protocolSha256:hash(protocol),totals,policies,rows,provenance};
}

const result = await runExperiment();
const serialized = JSON.stringify(result,null,2)+'\n';
const output = path.join(out,'replay.json');
if (process.argv.includes('--verify')) {
  if (await readFile(output,'utf8') !== serialized) throw new Error('Replay differs from saved results');
  console.log('Verified',result.rows.length,'held-out runs;',hash(serialized));
} else {
  await mkdir(out,{recursive:true});
  await writeFile(output,serialized);
  for (const [dataset,policies] of Object.entries(result.policies)) {
    for (const [host,policy] of Object.entries(policies)) {
      await writeFile(path.join(out,dataset+'-'+host+'.candidate.json'),JSON.stringify(policy,null,2)+'\n');
    }
  }
  console.log(JSON.stringify(result.totals,null,2));
}
