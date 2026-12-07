import {readVersionedArtifact} from './artifacts.mjs';

const maxBytes = 32 * 1024;
const sourceName = /\.(?:[cm]?[jt]sx?|c|cc|cpp|cxx|h|hpp|go|rs|py|sh|rb|java|kt|cs|scala|lua|php|r|sql)$/iu;

export function repairSourceTarget(state) {
  const latest = state.evidence['E'+(state.evidenceNext-1)];
  if (latest?.repeatedScratchProbe?.count !== 3) return null;
  const requested = state.delivery?.requested_artifacts?.filter(name=>sourceName.test(name)) ?? [];
  if (requested.length !== 1) return null;
  const [name] = requested;
  if (!/^[\w-][\w./-]*$/u.test(name) || name.split('/').some(p=>p.startsWith('.') || !p)) return null;
  const artifact = state.artifacts?.[name], version = state.dependencies?.[name];
  if (artifact?.baseline !== 'missing' || artifact.current !== version || !/^file:[a-f0-9]{64}$/u.test(version ?? '') ||
      latest.dependenciesBefore?.[name] !== version || latest.dependenciesAfter?.[name] !== version) return null;
  return {name,version,receipts:latest.repeatedScratchProbe.receipts};
}

export function sourceExcerpt(target, bytes) {
  if (!target || !bytes?.length || bytes.length > maxBytes) return null;
  let text;
  try { text = new TextDecoder('utf-8',{fatal:true}).decode(bytes); } catch { return null; }
  if (/[\x00-\x08\x0b\x0c\x0e-\x1f]/u.test(text)) return null;
  const lines = text.split(/\r?\n/u);
  const entry = lines.findIndex(line=>/\bmain\s*\(|\b__name__\s*==\s*['"]__main__['"]/u.test(line));
  const start = Math.max(0,entry);
  const excerpt = [];
  for (let i=start; i<Math.min(start+24,lines.length); i++) {
    const next = (i+1) + ': ' + lines[i].slice(0,175) + (lines[i].length>175?'…':'');
    if (excerpt.join('\n').length + next.length > 1400) break;
    excerpt.push(next);
  }
  return {...target,excerpt:excerpt.join('\n'),start_line:start+1,end_line:start+excerpt.length,
    full_source:{tool:'read',file_path:target.name},
    next_step:'Use this current producer and the measured discrepancy to identify a falsifiable implementation change. Re-run the public comparison after editing.'};
}

export async function refreshRepairSource(root,state) {
  const target = repairSourceTarget(state);
  if (!target) { delete state.repairSource; return; }
  if (state.repairSource?.version === target.version && state.repairSource.name === target.name &&
      state.repairSource.receipts.at(-1) === target.receipts.at(-1)) return;
  delete state.repairSource;
  const bytes = await readVersionedArtifact(root,target.name,target.version,maxBytes);
  const excerpt = sourceExcerpt(target,bytes);
  if (excerpt) state.repairSource=excerpt;
}
