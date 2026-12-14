// Work on the host's frozen evidence view. Never interpret output as a command.
// No fitted state, future action or benchmark-specific vocabulary enters here.
export const bodyModes = Object.freeze(['full', 'fold', 'outline', 'windows']);

const literal = '[literal stdout]\n';
const repeats = '[exact: ↻N repeats previous line N more times]\n';
const numbered = '[exact: implicit [L#] advances one source line]\n';
const prefixTag = '[exact: prepend to each line] ';
const excerpt = '[excerpt only; missing lines do not prove absence]';
const isHeader = text => [literal,repeats,numbered,prefixTag].some(tag => text.startsWith(tag));
const indexedLine = /^\[L([1-9]\d{0,8})\] (.*)$/u;
const repeatLine = /^↻([1-9]\d{0,4})$/u;

function encodeFold(text) {
  const lines = text.split('\n');
  let best = isHeader(text) ? literal + text : text;
  function consider(candidate) {
    if (Buffer.byteLength(candidate) < Buffer.byteLength(best)) best = candidate;
  }
  if (lines.length < 2) return best;
  if (lines.every(line => !repeatLine.test(line))) {
    const rows = [];
    for (let i=0; i<lines.length;) {
      let end = i+1;
      while (end < lines.length && lines[end] === lines[i] && end-i <= 99999) end++;
      rows.push(lines[i]);
      if (end>i+1) rows.push('↻'+(end-i-1));
      i = end;
    }
    consider(repeats + rows.join('\n'));
  }

  // Frozen Delta sometimes prepends an excerpt warning and source number to
  // every line. Keep source discontinuities explicit and initial zeros intact.
  const preamble = lines[0] === excerpt;
  const body = lines.slice(preamble ? 1 : 0);
  if (body.length && body.every(line => indexedLine.test(line))) {
    const rows = preamble ? [excerpt] : [];
    let previous = -1;
    for (const line of body) {
      const [,number,original] = indexedLine.exec(line);
      rows.push(Number(number) === previous+1 && !indexedLine.test(original) ? original : line);
      previous = Number(number);
    }
    consider(numbered + rows.join('\n'));
  }

  // Share a verbatim prefix when the same preamble affects every output row.
  // Retain terminal LF exactly; it contributes one empty row during decoding.
  const trailingLF = lines.at(-1) === '';
  const content = trailingLF ? lines.slice(0,-1) : lines;
  if (content.length >= 4) {
    let prefix = content[0];
    for (const line of content.slice(1)) {
      let i = 0;
      while (i < prefix.length && line[i] === prefix[i]) i++;
      prefix = prefix.slice(0,i);
      if (prefix.length < 8) break;
    }
    if (prefix.length >= 8 && !/[\uD800-\uDBFF]$/u.test(prefix) && !/[\r\n]/u.test(prefix)) {
      const suffixes = content.map(line=>line.slice(prefix.length));
      // Explicit LF bit distinguishes a final empty suffix from an empty row.
      const header = prefixTag + JSON.stringify([prefix,trailingLF]) + '\n';
      consider(header + suffixes.join('\n'));
    }
  }
  return best;
}

// Restrict expansion to the frozen display scale. Callers may raise the limit
// for larger trusted views. Raw receipts are always independently retrievable.
export function expandFold(text, maxChars=64*1024) {
  if (typeof text !== 'string' || !Number.isSafeInteger(maxChars) || maxChars < 0) throw new TypeError('Invalid fold input');
  if (text.startsWith(literal)) return text.slice(literal.length);
  let rows = [], size = 0;
  function add(line,count=1) {
    size += (line.length+1)*count;
    if (size-1 > maxChars) throw new RangeError('Fold expansion exceeds limit');
    for (let i=0; i<count; i++) rows.push(line);
  }
  if (text.startsWith(repeats)) {
    let previous;
    for (const line of text.slice(repeats.length).split('\n')) {
      const match = repeatLine.exec(line);
      if (match) {
        if (previous === undefined) throw new Error('Missing repeated line');
        add(previous,Number(match[1]));
      } else {
        add(line);
        previous=line;
      }
    }
  } else if (text.startsWith(numbered)) {
    let previous = 0;
    for (const line of text.slice(numbered.length).split('\n')) {
      if (!rows.length && line === excerpt) {add(line); continue;}
      const explicit = indexedLine.exec(line);
      if (explicit) {
        previous = Number(explicit[1]);
        add(line);
      } else {
        if (!previous) throw new Error('Missing first source line');
        add('[L'+(++previous)+'] '+line);
      }
    }
  } else if (text.startsWith(prefixTag)) {
    const end = text.indexOf('\n');
    const header = JSON.parse(text.slice(prefixTag.length,end));
    if (end < 0 || !Array.isArray(header) || header.length !== 2 ||
        typeof header[0] !== 'string' || typeof header[1] !== 'boolean') throw new Error('Malformed shared prefix');
    const [prefix,trailingLF] = header;
    for (const line of text.slice(end+1).split('\n')) add(prefix+line);
    if (trailingLF) add('');
  } else return text;
  return rows.join('\n');
}

const errorLine = /^(?:\[L\d+\] )?\s*(?:traceback \(most recent call last\)|(?:fatal(?: error)?|error|exception|assertionerror|panic):|FAILED\s+\S|[A-Za-z.]+(?:Error|Exception):)/imu;
const diagnostic = /\b(?:error|failed|expected|actual|assertion|warning|threshold|tolerance|accuracy|mismatch|passed)\b/iu;
const numericField = /(?:[A-Za-z_][\w.-]*["']?\s*[:=]\s*|[<>]=?\s*)[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?/iu;
const declaration = /^\s*(?:(?:export|public|private|static|async|inline|const|abstract)\s+)*(?:(?:class|struct|enum|function|interface|def|fn|typedef|import|from)\b|[A-Za-z_]\w*\s+[*&]?[A-Za-z_]\w*\s*\()/u;
const pathTerm = /(?:[.~\w-]+[/\\])+[\w.-]+|[\w-]+\.(?:py|c|h|cpp|js|json|csv|txt|yaml|rs)\b/u;
function scoreLine(line) {
  line = line.replace(/^\[L\d+\] /u,'');
  if (line === excerpt || /\bdisplay omitted\b/u.test(line)) return 8;
  if (diagnostic.test(line) || /^(?:@@|--- |\+\+\+ )/u.test(line)) return 7;
  if (numericField.test(line)) return 6;
  if (declaration.test(line)) return 5;
  if (pathTerm.test(line)) return 4;
  if (/["'][^"'\n]+["']|\d+\.\d+/u.test(line)) return 2;
  return line.trim() ? 1 : 0;
}

// Preserve original character spans with readable gap markers. The candidate
// leaves numerical assignments, paths and declaration names in local context.
const spans = /(?:[A-Za-z_][\w.-]{0,40}["']?\s*[:=]\s*[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|(?:[\w.~+-]{1,80}[/\\]){1,8}[\w.~+-]{1,100}|[A-Za-z_][\w-]{0,80}\.(?:py|c|h|cpp|js|rs|json|csv|txt|yaml)\b|\b(?:class|struct|def|function|fn)\s+[A-Za-z_]\w*|\b(?:expected|actual|threshold|warning|failed|mismatch)\b|\b[A-Za-z]\w*(?:_[A-Za-z0-9]+)+\b|(?<![\w.])-?\d+\.\d{3,12}(?![\w.]))/giu;
function cropLine(line) {
  if (line.length < 400) return line;
  const matches = [...line.matchAll(spans)];
  const eligible = matches.filter(m => m.index > 65 && m.index+m[0].length < line.length-55);
  const indices = eligible.length > 4 ? [0, Math.floor((eligible.length-1)/3),
    Math.floor(2*(eligible.length-1)/3), eligible.length-1] : eligible.map((m,i)=>i);
  const intervals = [[0,68],[line.length-58,line.length]];
  for (const i of indices) {
    const m = eligible[i];
    intervals.push([Math.max(0,m.index-20),Math.min(line.length,m.index+m[0].length+22)]);
  }
  intervals.sort((a,b)=>a[0]-b[0]);
  const merged = [];
  for (const pair of intervals) {
    const last = merged.at(-1);
    if (last && pair[0] <= last[1]+12) last[1]=Math.max(last[1],pair[1]);
    else merged.push(pair);
  }
  const output = merged.map(([start,end]) => {
    if (start>0 && /[\uDC00-\uDFFF]/u.test(line[start])) start--;
    if (end<line.length && /[\uDC00-\uDFFF]/u.test(line[end])) end++;
    return line.slice(start,end);
  }).join(' […] ');
  return output.length+20 < line.length ? output : line;
}

function outline(text) {
  const lines = text.split('\n');
  if (lines.length<6 || text.length<450) return text;
  const visible = lines.map((line,i)=>({i,line,score:scoreLine(line)})).filter(row=>row.line.trim());
  if (visible.length<5) return text;
  const selected = new Set([visible[0].i,visible.at(-1).i]);
  let used = [...selected].reduce((sum,i)=>sum+lines[i].length+1,0);
  const cap = Math.ceil(text.length*0.55);
  // Resolve tied scores by favouring the ends on alternating passes so a long
  // block of uniform rows cannot silently consume all the early positions.
  const nearEnd = i => Math.min(i,lines.length-1-i);
  visible.sort((a,b)=>b.score-a.score || nearEnd(a.i)-nearEnd(b.i) || a.i-b.i);
  for (const {i,line,score} of visible) {
    if (selected.has(i)) continue;
    if (score < 7 && used+line.length+1>cap) continue;
    selected.add(i);
    used+=line.length+1;
  }
  const rows=[], ordered = [...selected].sort((a,b)=>a-b);
  let previous = -1;
  for (const i of ordered) {
    if (i>previous+1) rows.push('[… '+(i-previous-1)+' lines omitted]');
    rows.push(lines[i]);
    previous=i;
  }
  if (previous<lines.length-1) rows.push('[… '+(lines.length-previous-1)+' lines omitted]');
  return rows.join('\n');
}

export function projectBody(mode,view) {
  if (!bodyModes.includes(mode)) throw new TypeError('Unknown body projection '+mode);
  if (typeof view.stdout !== 'string' || typeof view.stderr !== 'string') throw new TypeError('Expected terminal view');
  const result = {stdout:view.stdout,stderr:view.stderr};
  if (mode==='full') return result;
  // Failed or incomplete observations keep every displayed diagnostic line.
  // Escape reserved text only in the reversible mode to retain an exact codec.
  if (view.complete===false || (view.exitCode!=null && view.exitCode!==0) ||
      errorLine.test(view.stdout) || errorLine.test(view.stderr)) {
    if (mode==='fold' && isHeader(view.stdout)) result.stdout=literal+view.stdout;
    return result;
  }
  if (mode==='fold') return {...result,stdout:encodeFold(view.stdout)};
  const text = mode==='outline' ? outline(view.stdout) : view.stdout.split('\n').map(cropLine).join('\n');
  if (text===view.stdout) return result;
  const shown = '[excerpt; full receipt by ID]\n'+text;
  return Buffer.byteLength(shown)<Buffer.byteLength(view.stdout) ? {...result,stdout:shown} : result;
}
