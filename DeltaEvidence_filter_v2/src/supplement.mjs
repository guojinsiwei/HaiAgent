import {anchors} from './demand.mjs';
import {projectTerminal} from './vendor/terminal.mjs';

const pathLike = /[/\\]|\.(?:csv|tsv|jsonl?|py|mjs|js|ts|cc|c|cpp|h|rs|sh|log|md|txt|xml|ya?ml|toml|png|ppm|pdf|html|go|sql)$/i;
function kind(word) {
  if (/^-?\d+\.\d+$/.test(word)) return 'numbers';
  return pathLike.test(word) ? 'paths' : 'symbols';
}

// Source text is data; copy verbatim fragments with nearby context. The choice
// of field types is trained across tasks and contains no historical literals.
export function supplements(view,raw) {
  const output = {paths:[],symbols:[],numbers:[]};
  if (view.complete === false || raw.stdout.length <= 1800) return output;
  const displayed = anchors(view.stdout);
  const source = projectTerminal(raw.stdout).text;
  if (source === view.stdout) return output;
  const limit = 16000;
  const samples = source.length <= 2*limit ? [source] :
    [source.slice(0,limit).replace(/[^\n]*$/,''),source.slice(-limit).replace(/^[^\n]*\n?/, '')];
  const found = new Set();
  for (const sample of samples) {
    for (const line of sample.split('\n')) {
      // Bounded region and count. Oversized unbroken records remain available
      // through the raw receipt instead of silently splitting identifiers.
      if (!line.trim() || line.length > 2048) continue;
      for (const word of anchors(line)) {
        const list = output[kind(word)];
        if (displayed.has(word) || found.has(word) || list.length >= 3) continue;
        found.add(word);
        const start = line.indexOf(word);
        const left = Math.max(0,start-20), right = Math.min(line.length,start+word.length+22);
        const part = (left?'…':'') + line.slice(left,right) + (right<line.length?'…':'');
        if (!list.includes(part)) list.push(part);
      }
    }
  }
  return output;
}
