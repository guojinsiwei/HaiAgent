import test from 'node:test';
import assert from 'node:assert/strict';
import {apiCovered,references,ground,directGuide,nativeNotice} from './direct83.mjs';
const op={tool:'bash',locator:'search_notes',witness:'note_id',check:'Read a public note id'};
const q={scope:'S',domain:'appworld',route:'D1',action:'deepen'};
const prefix="python /opt/experiment/client.py --read-only <<'PY'\n";
const row={executed:true,tool:'bash',before:'S',after:'S',exitCode:0,complete:true,
    command:prefix+"print(apis.simple_note.search_notes(query='sample'))\nPY",
    stdout:'[{"note_id": 5, "token":"abcd", "description": "get_password"}]'};
test('derive only public operation names and response field names',()=>{
  const r=references([row,{...row,command:'',stdout:'list_private_items',exitCode:1}],'appworld');
  assert.deepEqual(r.methods,['search_notes']);
  assert.deepEqual(r.fields,['note_id','description']);
  assert.doesNotMatch(JSON.stringify(r),/abcd|sample|token/);
});
test('new proposals must fit the active interface',()=>{
  for(const bad of [{check:'Read kz_history'}, {locator:'incoming_request_text'}, {tool:'read'},
      {witness:'note id'},{witness:'search_notes'},{locator:'show_api_doc'}]){
    assert.equal(ground({...op,...bad},q),null);
  }
  assert.equal(ground(op,{domain:'swegym'}),null);
  assert.deepEqual(ground(op,q),op);
});
test('native AppWorld public field coverage requires a single real read and a returned field',()=>{
  assert.equal(apiCovered(op,row),true);
  for(const bad of [{stdout:'note_id'}, {stdout:'[{"other":5}]'},
     {command:row.command.replace(' --read-only','')},{command:row.command.replace('search_notes','search_notebooks')},
     {command:prefix+"# apis.simple_note.search_notes()\nprint(5)\nPY"},
     {command:prefix+"apis.simple_note.search_notes()\nprint({'note_id': 5})\nPY"},
     {command:prefix+"apis.simple_note.search_notes()\nprint(apis.simple_note.get_notes())\nPY"}]){
    assert.equal(apiCovered(op,{...row,...bad}),false);
  }
});
test('documentation visit must return the exact documented method',()=>{
  const doc={...op,locator:'show_api_doc',witness:'search_notes'};
  const api={command:prefix+"print(apis.api_docs.show_api_doc(app_name='simple_note',api_name='search_notes'))\nPY",
     stdout:'{"api_name":"search_notes","description":"List"}'};
  assert.ok(apiCovered(doc,api));
  assert.ok(!apiCovered(doc,{...api,stdout:"search_notes"}));
  assert.ok(!apiCovered(doc,{...api,stdout:api.stdout.replace('search_notes','search_users')}));
});
test('guide uses scoped identifiers without exporting results or asking for generated output',()=>{
  const ctx={memories:[]};
  directGuide({...q},ctx,[row,{...row,before:'Z',after:'Z',stdout:'list_private_items'}]);
  const msg=nativeNotice(q,op,ctx,'route-check-0123456789ab');
  assert.doesNotMatch(JSON.stringify(ctx)+msg,/list_private_items|abcd|Print "/);
  assert.match(msg,/search_notes/);
});
