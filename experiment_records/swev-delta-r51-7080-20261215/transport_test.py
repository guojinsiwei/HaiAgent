"""Reproduce the two terminal_index_mismatch receipts using synthetic payloads."""
from pathlib import Path
import shutil,tempfile,subprocess,sys
from prepare_retry import ROOT,adapt_guard,sha,SHA
base=ROOT/'delta2_evo'/'infra' if (ROOT/'delta2_evo').exists() else ROOT.parents[1]/'delta2_evo'/'infra'
assert sha(ROOT/'pair-stream.mjs')==SHA and sha(base/'stream.mjs')=='fe89b88a6c2f2352c409c6ff3b581e3a6acdad57e0be90e976e90e58b380e3a8'
with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
    folder=Path(tmp)
    shutil.copyfile(ROOT/'pair-stream.mjs',folder/'pair-stream.mjs')
    shutil.copyfile(base/'stream.mjs',folder/'stream.mjs')
    (folder/'responses.mjs').write_text(adapt_guard((base/'responses.mjs').read_text()))
    tests=(base/'responses.test.mjs').read_text()+r"""
import {completedStream as legacy} from './stream.mjs';
import {completedStream as fixed} from './pair-stream.mjs';
const rs={type:'reasoning',id:'r01'};
for(const [i,items] of [[1,[tool]],[0,[rs,tool]]])test('bound solo call, compact or expanded summary '+i,async t=>{
 const replay=()=>wire(created,added(tool,i),{type:'response.function_call_arguments.delta',
    item_id:tool.id,delta:tool.arguments,output_index:i},output(tool,i),complete({output:items}));
 const old=await legacy(replay());
 assert.deepEqual(old.toolIssue,{issues:['terminal_index_mismatch'],started:1,done:1,terminal:1});
 const r=setup(t,replay());
 const text=await (await callTool(r)).text();
 assert.equal(text.match(/event: response.output_item.done/g)?.length,1);
 assert.equal(text.includes('output_item.added'),false);
 assert.deepEqual([r.audit().ok,r.audit().tokens,r.sent.length,r.charged.length],[true,34,1,1]);
 assert.match(r.events(),/unique_function/);
 assert.equal(r.events().match(/"event":"release"/g)?.length,1);
});
test('refuse shifted identity, malformed, reordered, duplicate, orphan or ambiguous items',async()=>{
 const changed={...tool,arguments:'{"v":1}'};
 for(const frames of [
   [added(tool,1),output(tool,1),complete({output:[{...tool,call_id:'oops'}]})],
   [added(tool,1),output(tool,1),complete({output:[changed]})],
   [added(tool,1),output(damaged,1),complete({output:[damaged]})],
   [added(tool,1),output(tool,1),added(other,0),output(other,0),complete({output:[tool,other]})],
   [added(tool,1),output(tool,1),output(tool,1),complete({output:[tool]})],
   [added(tool,1),complete({output:[tool]})],
   [added(tool,1),output(tool,2),complete({output:[tool]})],
   [added(tool,1),output(tool,1),complete({output:[tool,{...rs,id:tool.id}]})],
   [output(rs,1),added(tool,1),output(tool,1),complete({output:[tool]})],
 ]){const x=await fixed(wire(...frames));assert.equal(x.body,null);assert.equal(x.reject,'invalid_gpt_tool_arguments');}
});
"""
    (folder/'wire.test.mjs').write_text(tests)
    sys.exit(subprocess.call(['node','--test','wire.test.mjs'],cwd=folder))
