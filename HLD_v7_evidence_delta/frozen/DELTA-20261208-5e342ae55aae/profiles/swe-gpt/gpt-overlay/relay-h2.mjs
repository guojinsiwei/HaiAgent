// Only model traffic uses this dispatcher. Authentication and settlement stay in the original wrappers.
import {ProxyAgent, fetch as undiciFetch} from 'undici';
import {appendFileSync} from 'node:fs';
import {channel} from 'node:diagnostics_channel';
const endpoint = 'https://api.relaycore.cn/v1/responses';
const fetchOther = globalThis.fetch;
let dispatcher;
const record = entry => {
  if (process.env.PAIRED_AUDIT_DIR) {
    appendFileSync(process.env.PAIRED_AUDIT_DIR+'/relay-wire.jsonl', JSON.stringify({time:Date.now(),...entry})+'\n');
  }
};
channel('undici:client:connected').subscribe(({connectParams,socket}) => {
  if (connectParams.hostname === 'api.relaycore.cn' || socket.servername === 'api.relaycore.cn') {
    record({event:'connected', alpn:socket.alpnProtocol});
  }
});
globalThis.fetch = async (input, init) => {
  const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  if (url !== endpoint) return fetchOther(input, init);
  dispatcher ??= new ProxyAgent({uri:process.env.HTTPS_PROXY, connections:1,
    allowH2:true, requestTls:{allowH2:true, preferH2:true, ecdhCurve:'X25519:P-256'},
    h2Options:{pingInterval:10000}});
  const response = await undiciFetch(input,{...init, dispatcher,redirect:'error'});
  record({event:'headers',status:response.status});
  return response;
};
