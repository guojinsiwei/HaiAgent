import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {existsSync,mkdtempSync,rmSync,writeFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {homedir,tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {auditForkRecords,auditWholeTaskProof,historyFamily,historyPolicies,independentFamily} from '../evolution/fork-selection.mjs';
import {verifyPromotion} from '../evolution/verify-promotion.mjs';

const reason='repeated_history_reads';
function pair(task, {before=1,after=1,tokens=70,changed=['history3']}={}) {
  return Object.keys(historyPolicies).map(arm=>{
    const hit=changed.includes(arm);
    return {task,arm,reward:arm==='fixed'?before:after,tokens:arm==='fixed'?100:tokens,
      executedChanges:Number(hit),executedReasons:hit?[reason]:[],
      firstExecutedFixedDivergence:hit?{reason,confirmation:'planner_response_completed',action:'review',fixedAction:'continue'}:null};
  });
}
const audit=(...tasks)=>auditWholeTaskProof(tasks.flat(),historyFamily);

test('history selection only credits completed interventions on multiple matched whole tasks',()=>{
  const wins={before:0,after:1,tokens:200};
  const cheap={before:0,after:0,tokens:1};
  const tie={changed:['history3','history5']};
  const variance={...wins,changed:[],tokens:1};
  assert.equal(audit(pair('a',variance),pair('b',variance)).selected,'fixed');
  assert.equal(audit(pair('a',wins)).selected,'fixed');
  assert.equal(audit(pair('a',wins),pair('b',wins)).selected,'history3');
  assert.equal(audit(pair('a'),pair('b')).selected,'history3');
  assert.equal(audit(pair('a',tie),pair('b',tie)).selected,'history5');
  assert.equal(audit(pair('a',cheap),pair('b',cheap)).selected,'fixed');
  assert.equal(audit(pair('a'),pair('b',cheap)).selected,'fixed');
  assert.equal(audit(pair('a'),pair('b'),pair('c',{after:0,changed:[]})).selected,'fixed');
  assert.equal(audit(pair('a'),pair('b'),pair('c',{tokens:999,changed:[]})).selected,'fixed');
  const fake=pair('a');
  fake[1].firstExecutedFixedDivergence.confirmation='requested';
  assert.throws(()=>audit(fake,pair('b')),/completed history review/);
  assert.throws(()=>audit(pair('a').slice(1),pair('b')),/Invalid outcome/);
  assert.throws(()=>auditForkRecords([],historyFamily),/whole-task/);
  assert.throws(()=>auditWholeTaskProof(pair('a'),independentFamily),/Incomplete/);
});

test('a sealed selection alone cannot authorize history promotion without the original campaign',t=>{
  const dir=mkdtempSync(path.join(tmpdir(),'history-selection-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  function verify(extra) {
    const record={schema:4,policyFamily:historyFamily,decision:'promote',selected:'history3',
      baselinePolicy:historyPolicies.fixed,selectedPolicy:historyPolicies.history3,...extra};
    const selectionId=createHash('sha256').update(JSON.stringify(record)).digest('hex');
    writeFileSync(path.join(dir,'selection.json'),JSON.stringify({...record,selectionId}));
    return verifyPromotion(dir);
  }
  assert.throws(()=>verify({developmentCampaign:dir}),/original whole-task campaign/);
  const evidence=pair('a').concat(pair('b'));
  assert.throws(()=>verify({developmentCampaign:dir,evidence}),/timing-plan.json/);
});

test('history development and promoted validation use the same thresholds and disjoint rosters',()=>{
  const embedded=path.join(homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe');
  const python=process.env.PYTHON || (existsSync(embedded)?embedded:'python3');
  const script=fileURLToPath(new URL('../scripts/stage-tb2.py',import.meta.url));
  const result=execFileSync(python,['-B','-c',String.raw`
import json,runpy,sys,tempfile
from pathlib import Path
m=runpy.run_path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    def plan(mode,**kw):
        spec=dict(kw,sourceHash='src')
        m['write'](root/'paired-study.json',dict(spec,studyId=m['digest'](m['compact'](spec))))
        return m['plan'](root,mode,'src')['policies']
    def reject(mode,**kw):
        try: plan(mode,**kw)
        except ValueError: return
        raise AssertionError('unsafe study')
    dev=dict(tasks=['a','b'],heldout=['c'],policyFamily='history-v5')
    arms=plan('develop-no-monitor',**dev)
    reject('develop-no-monitor',**dev,previouslyExposed=['c'])
    reject('develop-no-monitor',**dict(dev,heldout=['a']))
    reject('develop-no-monitor',**dict(dev,heldout=['cobol-modernization']))
    for arm in ('history3','history5'):
        sel=dict(schema=4,studyId='abc',selectionId='def',sourceHash='src',selected=arm,selectedPolicy=arms[arm],
                 baselinePolicy=arms['fixed'],decision='promote',evidence=[{}],policyFamily='history-v5',
                 developmentTasks=dev['tasks'],heldout=dev['heldout'])
        def registration(**changes):
            m['write'](root/'selection.json',dict(sel,**changes))
            return dict(tasks=['c'],excluded=dev['tasks'],developmentStudy='abc',policyFamily='history-v5',
                        selectionSha256=m['sha'](root/'selection.json'))
        mode='evolved-no-monitor'
        assert plan(mode,**registration())==dict(fixed=arms['fixed'],evolved=arms[arm])
        reject(mode,**dict(registration(),developmentStudy='def'))
        reject(mode,**dict(registration(),tasks=['d']))
        reject(mode,**dict(registration(),policyFamily='independent-v4'))
        reject(mode,**registration(evidence=[]))
        reject(mode,**registration(decision='keep-fixed'))
        reject(mode,**registration(selectedPolicy=dict(arms[arm],historyRepeats=1)))
    print(json.dumps(arms))
`,script],{encoding:'utf8'});
  assert.deepEqual(JSON.parse(result),historyPolicies);
});

test('container rejects a wrong history arm, an extra treatment or an active Monitor',async t=>{
  const entry=new URL('../scripts/monitor-ablation.mjs',import.meta.url);
  const hook=registerHooks({resolve(name,context,next){
    if(context.parentURL===entry.href) {
      const source=name==='node:fs'?'export const readFileSync=file=>file,writeFileSync=()=>{};':
        name==='/opt/hld-old/src/plugin.mjs'?'export const apply=()=>true,name="test",inject=[];':null;
      if(source)return {url:'data:text/javascript,'+encodeURIComponent(source),shortCircuit:true};
    }
    return next(name,context);
  }});
  const keys=['DELTA_MONITOR_ARM','DELTA_REVIEW_POLICY','DELTA_TRIAL_ARM'];
  const prior=keys.map(k=>process.env[k]);
  t.after(()=>{
    hook.deregister();
    keys.forEach((k,i)=>{if(prior[i]===undefined)delete process.env[k];else process.env[k]=prior[i];});
  });
  const {apply}=await import(entry);
  function run(arm,policy,monitorEnabled=false) {
    process.env.DELTA_MONITOR_ARM=monitorEnabled?'monitor-on':'monitor-off';
    process.env.DELTA_TRIAL_ARM=arm;
    process.env.DELTA_REVIEW_POLICY=JSON.stringify(policy);
    return apply({}, {enabled:true,full:true,semanticPlannerEnabled:true,criticEnabled:true,monitorEnabled});
  }
  for(const name of ['history3','history5']) {
    assert.equal(await run(name,historyPolicies[name]),true);
    assert.equal(await run('evolved',historyPolicies[name]),true);
    await assert.rejects(run(name,historyPolicies[name],true),/configuration/);
  }
  await assert.rejects(run('history3',historyPolicies.history5),/configuration/);
  await assert.rejects(run('evolved',{...historyPolicies.history5,readRepeats:3}),/configuration/);
});
