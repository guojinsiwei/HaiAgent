import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {gunzipSync} from 'node:zlib';
import {panelMessage} from '../src/panel-updates.mjs';
import {decodePanelDelta} from './decode-panel-delta.mjs';

const path=new URL('./archived-panel-slices.json.gz',import.meta.url);
const fixtures=JSON.parse(gunzipSync(readFileSync(path)));
for(const {trial,panels} of fixtures) {
  test(trial+' preserves the complete archived panel across a lost anchor',()=>{
    const nodes=[], events=[];
    const entry={agent:{session:{surface:{nodes},eventAt:n=>events[n]}}};
    let decoded=null, deltas=0, full=0, routeProgress=0;
    for(const [step,panel] of panels.entries()) {
      // DSH can compact the surface between two steps, dropping the previous
      // KZ anchor or one of its patches. Drop both the visible and decoder state.
      if(step===panels.length-1){nodes.length=0;decoded=null;}
      const message=panelMessage(entry,panel.json,spec=>({...spec,id:'message-'+step}));
      if(message) {
        const s=message.content[0].text,value=JSON.parse(s.slice(s.indexOf('\n')+1));
        if(Object.hasOwn(value,'replace')) {
          decoded=decodePanelDelta(decoded,value); deltas++;
          if(value.route_progress)routeProgress++;
        } else { decoded=value;full++; }
        events[step]={type:'user/message', data:message}; nodes.push(step);
      }
      assert.deepEqual(decoded,JSON.parse(panel.json));
    }
    assert.equal(full,2);
    assert.ok(deltas>=1);
    assert.ok(routeProgress>=1,'an archived ordinary step exercises the route counter update');
  });
}
