import {test} from 'node:test';
import assert from 'node:assert/strict';
import {GUIControls} from '../yz_source/src/gui-controls.mjs';

const fixture=enabled=>({taskMemoryEnabled:enabled,instruction:'Inspect UI',
  planner:{active:()=>null},memory:{state:{items:[{id:'M1',conclusion:'SECRET_LESSON'}]}},
  state:{current:'F1',frames:[{id:'F1',sha256:'frame'}],evidence:{E1:{id:'E1',frame_ids:['F0','F1'],
    semanticRoute:'SECRET_ROUTE',action:{objective_command:'pyautogui.click(1,2)',
      description:'SECRET_EXPLANATION'},stdout:'receipt',receipt_status:'unknown'}}}});

test('memory-disabled archive allows raw evidence and frames but excludes memory and experiment IDs',()=>{
  const control=new GUIControls('t'),c=fixture(false);
  for(const id of ['M1','S1','X1'])assert.throws(()=>control.history({id},c),/only raw E\/F\/T/);
  const result=control.history({id:'E1',limit:6000},c);
  assert.match(result.text,/pyautogui.click/);
  assert.doesNotMatch(result.text,/SECRET_/);
  assert.equal(result.source,'same_task_raw_archive');
  assert.deepEqual(control.history({id:'F1'},c).frame_ids,['F1']);
  assert.equal(control.history({query:'SECRET_ROUTE'},c).text,'[]');
  assert.match(control.history({query:'pyautogui.click'},c).text,/E1/);
});

test('disabled archive view hides historical experiment summaries and old cached interpretations',()=>{
  const control=new GUIControls('t'),c=fixture(false);
  control.state.history={source:'same_task_archive',text:'SECRET_LESSON'};
  control.state.experiments=[{id:'X1',hypothesis:'SECRET_HYPOTHESIS',supports:'yes',refutes:'no'}];
  const view=control.view(c);
  assert.deepEqual(view.experiments,[]);assert.equal(view.history,null);
  control.history({id:'E1'},c);
  assert.equal(control.view(c).history.source,'same_task_raw_archive');
  assert.equal(control.state.experiments.length,1,'archive retained for offline audit');
});

test('full arm retains existing archive capability',()=>{
  const control=new GUIControls('t'),c=fixture(true);
  assert.match(control.history({id:'M1'},c).text,/SECRET_LESSON/);
  assert.match(control.history({id:'E1'},c).text,/SECRET_EXPLANATION/);
});

test('disabled view preserves the immediate unconsumed result needed by the dispatch gate',()=>{
  const control=new GUIControls('t'),c=fixture(false);
  control.state.experiments=[{id:'X1',hypothesis:'OLD_ARCHIVE',followup_dispatched:true},
    {id:'X2',hypothesis:'NO_REUSABLE_SUMMARY',status:'unknown',reason:'Latest action had no receipt',
      evidence_ids:['E1'],followup_dispatched:false}];
  const view=control.view(c);
  assert.equal(view.current_result.id,'X2');
  assert.equal(view.current_result.reason,'Latest action had no receipt');
  assert.doesNotMatch(JSON.stringify(view),/OLD_ARCHIVE|NO_REUSABLE_SUMMARY/);
  control.state.resultDecision={result_id:'X2',action:'verify',reason:'Inspect current screenshot'};
  assert.equal(control.before(c,[{op:'click',args:[1,2]}]).allowed,true);
});
