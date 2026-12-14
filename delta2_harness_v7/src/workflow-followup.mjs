import {isDeepStrictEqual} from 'node:util';

const tools = {
  bash: ['command'], read: ['file_path', 'path'], grep: ['pattern'], glob: ['pattern']
};
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);

// A probe is a matcher for a future Solver action. This module never runs it.
export function validProbe(probe) {
  if (!object(probe) || Object.keys(probe).sort().join(',') !== 'arguments,tool' ||
      !Object.hasOwn(tools, probe.tool) || !object(probe.arguments)) return false;
  const args = probe.arguments;
  if (!tools[probe.tool].some(name => typeof args[name] === 'string' && args[name].trim())) return false;
  return Object.entries(args).every(([key,val]) =>
    /^[a-zA-Z][a-zA-Z0-9_]{0,40}$/.test(key) &&
    ((typeof val === 'string' && val.length <= 2048) || typeof val === 'boolean' || Number.isSafeInteger(val))) &&
    JSON.stringify(args).length <= 4096;
}

export function attachComparison(route, alternatives, comparison) {
  const {choice,check,continue_if,switch_if,assessment,evidence_ids,probe} = comparison;
  if (probe != null && !validProbe(probe)) throw Error('Invalid observation matcher');
  route.delta2Comparison = structuredClone({alternatives, choice, check, continue_if, switch_if, assessment,
    evidence_ids, ...(probe ? {probe} : {}), receipt:null, inFlight:[]});
}

function argumentIdentity(args) {
  // DSH's descriptive label describes the action for the UI, not what is executed.
  return Object.fromEntries(Object.entries(args).filter(([name]) => name !== 'description'));
}

export function noteComparisonDispatch(route, call) {
  const state = route?.delta2Comparison;
  if (!state?.probe || state.receipt || call.name !== state.probe.tool || !call.callId ||
      !object(call.arguments) || !isDeepStrictEqual(argumentIdentity(call.arguments),
        argumentIdentity(state.probe.arguments))) return;
  const dispatch = {callId:call.callId, turn:call.turn ?? null};
  if (!state.inFlight.some(item => isDeepStrictEqual(item,dispatch))) {
    state.inFlight.push(dispatch);
    state.inFlight = state.inFlight.slice(-8);
  }
}

export function observeComparison(route, row) {
  const state = route?.delta2Comparison;
  if (!state?.probe || state.receipt || row.semanticRoute !== route.id || row.tool !== state.probe.tool ||
      !/^E[1-9]\d*$/.test(row.id) || (row.jobStage && row.jobStage !== 'final')) return null;
  const index = state.inFlight.findIndex(item => item.callId === row.callId && item.turn === (row.turn ?? null));
  if (index < 0) return null;
  state.inFlight.splice(index, 1);
  if (row.executed !== true || row.complete !== true || row.nativeToolError ||
      row.timedOut || row.aborted || row.signal || row.terminationSignal) return null;
  // Store the reference only. The next planner compares the actual output with
  // both predictions; successful execution says nothing about which is correct.
  state.receipt = {evidenceId:row.id,routeId:route.id};
  return {...state.receipt};
}
